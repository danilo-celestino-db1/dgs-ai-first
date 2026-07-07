// src/functions/feedback/validator.ts
// Input validation for POST /api/feedback.
// Isolates the Zod schema from the handler — same pattern as query/validator.ts.

import { z } from 'zod'

export const feedbackRequestSchema = z.object({
  queryId: z
    .string({ required_error: 'queryId is required' })
    .min(1, 'queryId must not be empty'),
  rating: z
    .number({ required_error: 'rating is required' })
    .int('rating must be an integer')
    .min(1, 'rating must be between 1 and 5')
    .max(5, 'rating must be between 1 and 5'),
  comment: z
    .string()
    .max(2000, 'comment must be at most 2000 characters')
    .optional(),
  // attendantEmail intencionalmente ausente:
  // (a) não é necessário para o feedback ser útil
  // (b) armazenar e-mail do atendente exigiria justificativa de retenção (LGPD)
  // (c) o atendente já está identificado pela sessão do Teams — não há necessidade
  //     de repetir o e-mail no payload
})

export type FeedbackRequest = z.infer<typeof feedbackRequestSchema>
