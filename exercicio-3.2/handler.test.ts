// tests/unit/feedback/handler.test.ts
// Unit tests for the rewritten feedback handler.
// Covers: Zod validation, successful persistence, Cosmos error handling.
// All external dependencies mocked — no network calls.

import { describe, it, expect, vi, beforeEach } from 'vitest'
import { HttpRequest, InvocationContext } from '@azure/functions'

// Mock CosmosClient before importing the handler
// (module-level instantiation requires mocking before import)
vi.mock('@azure/cosmos', () => ({
  CosmosClient: vi.fn().mockImplementation(() => ({
    database: () => ({
      container: () => ({
        items: {
          create: vi.fn().mockResolvedValue({ resource: { id: 'feedback-123' } }),
        },
      }),
    }),
  })),
}))

// Set required env var before module loads
process.env.COSMOS_CONNECTION_STRING = 'AccountEndpoint=https://mock.documents.azure.com:443/;AccountKey=mock=='

const { feedbackHandler } = await import('../../../src/functions/feedback/handler.js')

// ─── Helpers ─────────────────────────────────────────────────────────────────

function makeRequest(body: unknown): HttpRequest {
  return {
    method: 'POST',
    url: 'http://localhost/api/feedback',
    headers: new Headers({ 'Content-Type': 'application/json' }),
    json: async () => body,
  } as unknown as HttpRequest
}

function makeContext(): InvocationContext {
  return {
    invocationId: 'test-invocation-id',
    log: vi.fn(),
    error: vi.fn(),
  } as unknown as InvocationContext
}

// ─── Tests ───────────────────────────────────────────────────────────────────

describe('feedbackHandler', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  describe('when the request is valid', () => {
    it('should return HTTP 200 with JSON { status: ok }', async () => {
      const request = makeRequest({ queryId: 'q-001', rating: 4, comment: 'Muito útil' })
      const context = makeContext()

      const response = await feedbackHandler(request, context)

      expect(response.status).toBe(200)
      const body = JSON.parse(response.body as string)
      expect(body).toEqual({ status: 'ok' })
    })

    it('should accept a request without comment (optional field)', async () => {
      const request = makeRequest({ queryId: 'q-002', rating: 5 })
      const context = makeContext()

      const response = await feedbackHandler(request, context)

      expect(response.status).toBe(200)
    })

    it('should NOT include attendantEmail in persisted document', async () => {
      const { CosmosClient } = await import('@azure/cosmos')
      const mockCreate = vi.fn().mockResolvedValue({})
      vi.mocked(CosmosClient).mockImplementationOnce(() => ({
        database: () => ({
          container: () => ({ items: { create: mockCreate } }),
        }),
      }) as any)

      const request = makeRequest({
        queryId: 'q-003',
        rating: 3,
        attendantEmail: 'atendente@novatech.com.br', // should be stripped
      })
      const context = makeContext()

      await feedbackHandler(request, context)

      // The document sent to Cosmos must not contain attendantEmail
      const calledWith = mockCreate.mock.calls[0]?.[0]
      expect(calledWith).not.toHaveProperty('attendantEmail')
      expect(calledWith).toHaveProperty('queryId', 'q-003')
      expect(calledWith).toHaveProperty('rating', 3)
    })
  })

  describe('when the request body is invalid', () => {
    it('should return HTTP 400 when queryId is missing', async () => {
      const request = makeRequest({ rating: 5 })
      const context = makeContext()

      const response = await feedbackHandler(request, context)

      expect(response.status).toBe(400)
      const body = JSON.parse(response.body as string)
      expect(body.error).toBe('validation_error')
      expect(body.details.some((d: { field: string }) => d.field === 'queryId')).toBe(true)
    })

    it('should return HTTP 400 when rating is out of range', async () => {
      const request = makeRequest({ queryId: 'q-004', rating: 6 })
      const context = makeContext()

      const response = await feedbackHandler(request, context)

      expect(response.status).toBe(400)
      const body = JSON.parse(response.body as string)
      expect(body.error).toBe('validation_error')
    })

    it('should return HTTP 400 when rating is a string instead of number', async () => {
      const request = makeRequest({ queryId: 'q-005', rating: '5' })
      const context = makeContext()

      const response = await feedbackHandler(request, context)

      expect(response.status).toBe(400)
    })

    it('should return HTTP 400 when body is not valid JSON', async () => {
      const request = {
        method: 'POST',
        url: 'http://localhost/api/feedback',
        headers: new Headers(),
        json: async () => { throw new SyntaxError('Unexpected token') },
      } as unknown as HttpRequest
      const context = makeContext()

      const response = await feedbackHandler(request, context)

      expect(response.status).toBe(400)
    })
  })

  describe('when Cosmos fails', () => {
    it('should return HTTP 500 with internal_error and not expose details', async () => {
      const { CosmosClient } = await import('@azure/cosmos')
      vi.mocked(CosmosClient).mockImplementationOnce(() => ({
        database: () => ({
          container: () => ({
            items: {
              create: vi.fn().mockRejectedValue(new Error('Connection refused')),
            },
          }),
        }),
      }) as any)

      const request = makeRequest({ queryId: 'q-006', rating: 2 })
      const context = makeContext()

      const response = await feedbackHandler(request, context)

      expect(response.status).toBe(500)
      const body = JSON.parse(response.body as string)
      expect(body).toEqual({ error: 'internal_error' })
      // Must not expose the original error message
      expect(response.body).not.toContain('Connection refused')
    })
  })
})
