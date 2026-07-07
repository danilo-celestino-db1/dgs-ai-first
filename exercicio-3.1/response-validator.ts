// src/services/response-validator.ts
// VERSÃO INICIAL — simulando output do GitHub Copilot antes do code review.
// Esta versão contém problemas intencionais documentados no code-review.md.

import { z } from 'zod'
import { logger } from '../shared/logger.js'
import type { QueryResponse } from '../shared/types.js'

// ─── Schema Zod do structured output ────────────────────────────────────────

export const modelResponseSchema = z.object({
  answer: z.string(),
  source_document: z.string(),
  confidence_score: z.number(),
})

export type ModelResponse = z.infer<typeof modelResponseSchema>

// ─── Resposta padrão segura ──────────────────────────────────────────────────

const SAFE_FALLBACK: QueryResponse = {
  answer:
    'Não foi possível processar esta resposta com segurança. ' +
    'Por favor, consulte um supervisor ou acesse o portal interno.',
  source_document: 'fallback',
  confidence: 'low',
  chunks_used: 0,
}

// ─── Guardrail 2: padrão de detecção ────────────────────────────────────────

const DANGEROUS_GOODS_PATTERN = /carga perigosa/i
const RETURN_PATTERN = /devolução/i
const NEGATION_PATTERN = /não|nunca|vedado|proibido|impossível|não é possível/i

// ─── Validador principal ─────────────────────────────────────────────────────

export function validateResponse(raw: unknown): QueryResponse {
  const log = logger.child({ module: 'response-validator' })

  // Etapa 1: validação de schema (structured output)
  const parsed = modelResponseSchema.safeParse(raw)

  if (!parsed.success) {
    log.warn({ errors: parsed.error.errors }, 'Structured output schema validation failed')
    return SAFE_FALLBACK
  }

  const response = parsed.data

  // Etapa 2: guardrail 1 — source_document obrigatório
  if (!response.source_document) {
    log.warn('Guardrail 1 triggered: source_document missing')
    return SAFE_FALLBACK
  }

  // Etapa 3: guardrail 2 — carga perigosa + devolução sem negativa
  const answer = response.answer
  if (
    DANGEROUS_GOODS_PATTERN.test(answer) &&
    RETURN_PATTERN.test(answer) &&
    !NEGATION_PATTERN.test(answer)
  ) {
    log.warn(
      { answer_excerpt: answer.slice(0, 120) },
      'Guardrail 2 triggered: dangerous goods return without negation',
    )
    return SAFE_FALLBACK
  }

  // Resposta aprovada — converter para QueryResponse
  return {
    answer: response.answer,
    source_document: response.source_document,
    confidence: response.confidence_score >= 0.7 ? 'high' : 'low',
    chunks_used: 0,
  }
}
