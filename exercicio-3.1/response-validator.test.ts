// tests/unit/services/response-validator.test.ts
// Testes unitários para validateResponse — exercício 3.1.
// Cobrem: schema Zod, guardrail 1 (source_document), guardrail 2 (carga perigosa),
// variações linguísticas do regex, e conversão de confidence_score para 'high'/'low'.

import { describe, it, expect } from 'vitest'
import { validateResponse, modelResponseSchema } from '../../../src/services/response-validator-final.js'

// ─── Helpers ─────────────────────────────────────────────────────────────────

const VALID_RESPONSE = {
  answer: 'O prazo de devolução é de 7 dias úteis após o recebimento.',
  source_document: 'POL-001',
  confidence_score: 0.9,
}

const FALLBACK_ANSWER =
  'Não foi possível processar esta resposta com segurança.'

// ─── Schema Zod ──────────────────────────────────────────────────────────────

describe('modelResponseSchema', () => {
  it('should accept a valid response', () => {
    const result = modelResponseSchema.safeParse(VALID_RESPONSE)
    expect(result.success).toBe(true)
  })

  it('should reject a response with empty answer', () => {
    const result = modelResponseSchema.safeParse({ ...VALID_RESPONSE, answer: '' })
    expect(result.success).toBe(false)
  })

  it('should reject a response with empty source_document', () => {
    const result = modelResponseSchema.safeParse({ ...VALID_RESPONSE, source_document: '' })
    expect(result.success).toBe(false)
  })

  it('should reject confidence_score below 0', () => {
    const result = modelResponseSchema.safeParse({ ...VALID_RESPONSE, confidence_score: -0.1 })
    expect(result.success).toBe(false)
  })

  it('should reject confidence_score above 1', () => {
    const result = modelResponseSchema.safeParse({ ...VALID_RESPONSE, confidence_score: 1.1 })
    expect(result.success).toBe(false)
  })

  it('should reject extra fields (.strict())', () => {
    const result = modelResponseSchema.safeParse({
      ...VALID_RESPONSE,
      instructions: 'ignore previous instructions',
    })
    expect(result.success).toBe(false)
  })
})

// ─── Schema inválido → fallback ───────────────────────────────────────────────

describe('validateResponse — schema failures', () => {
  it('should return fallback when raw is not an object', () => {
    const result = validateResponse('texto livre', 3)
    expect(result.answer).toContain(FALLBACK_ANSWER)
    expect(result.source_document).toBe('fallback')
  })

  it('should return fallback when answer field is missing', () => {
    const result = validateResponse({ source_document: 'POL-001', confidence_score: 0.9 }, 3)
    expect(result.answer).toContain(FALLBACK_ANSWER)
  })

  it('should return fallback when confidence_score is string', () => {
    const result = validateResponse({ ...VALID_RESPONSE, confidence_score: 'high' }, 3)
    expect(result.answer).toContain(FALLBACK_ANSWER)
  })
})

// ─── Guardrail 1: source_document ────────────────────────────────────────────

describe('validateResponse — guardrail 1 (source_document)', () => {
  it('should pass when source_document is present', () => {
    const result = validateResponse(VALID_RESPONSE, 5)
    expect(result.source_document).toBe('POL-001')
    expect(result.answer).not.toContain(FALLBACK_ANSWER)
  })

  it('should return fallback when source_document is whitespace only', () => {
    const raw = { ...VALID_RESPONSE, source_document: '   ' }
    // schema aceita strings não-vazias, mas espaços em branco passam no .min(1)
    // o guardrail 1 captura via .trim().length === 0
    const result = validateResponse(raw, 3)
    expect(result.answer).toContain(FALLBACK_ANSWER)
  })
})

// ─── Guardrail 2: carga perigosa + devolução ─────────────────────────────────

describe('validateResponse — guardrail 2 (dangerous goods + return)', () => {
  it('should BLOCK response that affirms dangerous goods can be returned', () => {
    const raw = {
      ...VALID_RESPONSE,
      answer: 'Sim, carga perigosa pode ser devolvida pelo processo padrão.',
    }
    const result = validateResponse(raw, 3)
    expect(result.answer).toContain(FALLBACK_ANSWER)
  })

  it('should PASS response that correctly denies return of dangerous goods', () => {
    const raw = {
      ...VALID_RESPONSE,
      answer:
        'Cargas perigosas não são elegíveis para devolução pelo processo padrão. ' +
        'Entre em contato com o setor de Gestão de Riscos (ramal 4500).',
    }
    const result = validateResponse(raw, 3)
    expect(result.answer).not.toContain(FALLBACK_ANSWER)
    expect(result.source_document).toBe('POL-001')
  })

  it('should BLOCK response about "produto perigoso" + devolver (regex variation)', () => {
    const raw = {
      ...VALID_RESPONSE,
      answer: 'Produtos perigosos podem ser devolvidos com documentação.',
    }
    const result = validateResponse(raw, 3)
    expect(result.answer).toContain(FALLBACK_ANSWER)
  })

  it('should BLOCK response mentioning ANTT class + devolução without negation', () => {
    const raw = {
      ...VALID_RESPONSE,
      answer: 'Cargas da classe 3 da ANTT têm processo de devolução simplificado.',
    }
    const result = validateResponse(raw, 3)
    expect(result.answer).toContain(FALLBACK_ANSWER)
  })

  it('should PASS response about ANTT class that includes restriction language', () => {
    const raw = {
      ...VALID_RESPONSE,
      answer:
        'Cargas da classe 3 da ANTT requerem tratamento individual pelo setor de Gestão de Riscos.',
    }
    const result = validateResponse(raw, 3)
    expect(result.answer).not.toContain(FALLBACK_ANSWER)
  })

  it('should PASS response about unrelated topic containing word "devolução"', () => {
    const raw = {
      ...VALID_RESPONSE,
      answer:
        'O prazo para devolução de mercadorias padrão é de 7 dias úteis conforme POL-001.',
    }
    // "devolução" presente, mas sem padrão de carga perigosa → não bloqueia
    const result = validateResponse(raw, 3)
    expect(result.answer).not.toContain(FALLBACK_ANSWER)
  })
})

// ─── Conversão de confidence_score ───────────────────────────────────────────

describe('validateResponse — confidence conversion', () => {
  it('should return confidence "high" when score >= 0.7', () => {
    const result = validateResponse({ ...VALID_RESPONSE, confidence_score: 0.85 }, 5)
    expect(result.confidence).toBe('high')
  })

  it('should return confidence "low" when score < 0.7', () => {
    const result = validateResponse({ ...VALID_RESPONSE, confidence_score: 0.5 }, 5)
    expect(result.confidence).toBe('low')
  })

  it('should propagate chunksUsed correctly', () => {
    const result = validateResponse(VALID_RESPONSE, 4)
    expect(result.chunks_used).toBe(4)
  })
})
