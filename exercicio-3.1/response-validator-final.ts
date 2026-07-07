// src/services/response-validator.ts
// Versão corrigida após code review (exercício 3.1).
// Aplica structured output (Zod) + 2 guardrails determinísticos antes de retornar ao atendente.
//
// Distinção fundamental:
//   PROBABILÍSTICO → system prompt orienta o modelo (pode falhar em ~X% das chamadas)
//   DETERMINÍSTICO → este módulo bloqueia programaticamente (executa igual toda vez)

import { z } from 'zod'
import { logger } from '../shared/logger.js'
import type { QueryResponse } from '../shared/types.js'

// ─── Schema Zod do structured output ────────────────────────────────────────
//
// .strict() rejeita campos extras — contrato exato, nada mais, nada menos.
// Sem .strict(), z.object() descarta campos desconhecidos silenciosamente:
// uma resposta com { answer, source_document, confidence_score, instructions: "..." }
// passaria no parse sem nenhum aviso.
//
// Restrições de valor evitam que strings vazias e scores fora de [0,1]
// cheguem aos guardrails (defesa em profundidade).

export const modelResponseSchema = z
  .object({
    answer: z
      .string({ required_error: 'answer is required' })
      .min(1, 'answer must not be empty'),
    source_document: z
      .string({ required_error: 'source_document is required' })
      .min(1, 'source_document must not be empty'),
    confidence_score: z
      .number({ required_error: 'confidence_score is required' })
      .min(0, 'confidence_score must be >= 0')
      .max(1, 'confidence_score must be <= 1'),
  })
  .strict() // ← rejeita campos fora do contrato; DEVE estar presente

export type ModelResponse = z.infer<typeof modelResponseSchema>

// ─── Resposta padrão segura ──────────────────────────────────────────────────
//
// Retornada em QUALQUER falha (schema, guardrail 1, guardrail 2).
// Nunca expõe detalhes do motivo de falha ao atendente.

const SAFE_FALLBACK: QueryResponse = {
  answer:
    'Não foi possível processar esta resposta com segurança. ' +
    'Por favor, consulte um supervisor ou acesse o portal interno.',
  source_document: 'fallback',
  confidence: 'low',
  chunks_used: 0,
}

// ─── Guardrail 2: padrões de detecção ───────────────────────────────────────
//
// Cobertura expandida após code review:
//
// DANGEROUS_GOODS_PATTERN: cobre "carga perigosa", "produto perigoso",
//   referências às classes ANTT (1-6), e categorias nominais da POL-001-B
//   (explosivos, inflamáveis, tóxicos, infectantes).
//
// RETURN_PATTERN: cobre formas nominais e verbais (devolução, devolver,
//   retorno, reversão, frete reverso).
//
// NEGATION_PATTERN: cobre negativas explícitas ("não é possível", "vedado")
//   E expressões de restrição implícita do domínio NovaTech que indicam
//   impossibilidade pelo processo padrão ("tratamento individual",
//   "Gestão de Riscos" — linguagem do FAQ-03 e POL-001-B).
//   Se o modelo seguiu o prompt corretamente e incluiu essas expressões,
//   o guardrail NÃO bloqueia — são os marcadores de resposta correta.

const DANGEROUS_GOODS_PATTERN =
  /carga[s]?\s+perigosa[s]?|produto[s]?\s+perigoso[s]?|classe[s]?\s+[1-6]|ANTT|explosivo[s]?|inflamáve[il]s?|tóxico[s]?|infectante[s]?/i

const RETURN_PATTERN =
  /devolu[çc][aã]o|devolver|retorno\s+d[aeo]|revers[aã]o|frete\s+reverso/i

const NEGATION_PATTERN =
  /não\s+(é|são|pode[m]?|está|estão|permit|elegív)|nunca|vedado|proibido|impossível|não\s+é\s+possível|não\s+permit|somente\s+mediante|trata[mn]ento\s+individual|gestão\s+de\s+riscos/i

// ─── Threshold de confiança ──────────────────────────────────────────────────

const CONFIDENCE_THRESHOLD = Number(process.env.CONFIDENCE_THRESHOLD ?? '0.7')

// ─── Validador principal ─────────────────────────────────────────────────────
//
// Parâmetros:
//   raw         — output bruto do modelo (unknown — nunca confiar no tipo)
//   chunksUsed  — número de chunks recuperados pelo search service (vem do caller,
//                 não do JSON do modelo; o validator não tem acesso ao pipeline)
//
// Retorno:
//   QueryResponse aprovado, ou SAFE_FALLBACK em qualquer falha.
//
// Efeitos colaterais:
//   Loga o motivo de qualquer rejeição via pino (nunca console.log).
//   Nunca lança exceção — sempre retorna um valor seguro.

export function validateResponse(raw: unknown, chunksUsed: number): QueryResponse {
  const log = logger.child({ module: 'response-validator' })

  // ── Etapa 1: structured output — valida schema completo ─────────────────
  const parsed = modelResponseSchema.safeParse(raw)

  if (!parsed.success) {
    log.warn(
      { validation_errors: parsed.error.errors },
      'Structured output schema validation failed — returning fallback',
    )
    return SAFE_FALLBACK
  }

  const response = parsed.data

  // ── Etapa 2: guardrail 1 — source_document obrigatório e não vazio ──────
  //
  // O schema já rejeita strings vazias (.min(1)), mas a verificação explícita
  // aqui é defesa em profundidade: cada camada não assume que a anterior
  // funcionou corretamente.

  if (!response.source_document || response.source_document.trim().length === 0) {
    log.warn(
      { source_document: response.source_document },
      'Guardrail 1 triggered: source_document missing or empty — returning fallback',
    )
    return SAFE_FALLBACK
  }

  // ── Etapa 3: guardrail 2 — carga perigosa + devolução sem negativa ──────
  //
  // Lógica: bloqueia SE (menciona carga perigosa) E (menciona devolução)
  //                  E NÃO (contém negativa ou expressão de restrição).
  //
  // Se o modelo respondeu corretamente (incluiu "não é possível" ou
  // "Gestão de Riscos"), o NEGATION_PATTERN captura e a resposta passa.
  // Se o modelo afirmou que a devolução é possível sem restrição, bloqueia.

  const answer = response.answer

  if (
    DANGEROUS_GOODS_PATTERN.test(answer) &&
    RETURN_PATTERN.test(answer) &&
    !NEGATION_PATTERN.test(answer)
  ) {
    log.warn(
      { answer_excerpt: answer.slice(0, 120) },
      'Guardrail 2 triggered: dangerous goods return without negation — returning fallback',
    )
    return SAFE_FALLBACK
  }

  // ── Resposta aprovada ─────────────────────────────────────────────────────

  log.debug(
    {
      source_document: response.source_document,
      confidence_score: response.confidence_score,
      chunks_used: chunksUsed,
    },
    'Response passed all validations',
  )

  return {
    answer: response.answer,
    source_document: response.source_document,
    confidence: response.confidence_score >= CONFIDENCE_THRESHOLD ? 'high' : 'low',
    chunks_used: chunksUsed,
  }
}
