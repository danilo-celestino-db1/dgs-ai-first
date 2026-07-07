// src/functions/feedback/handler.ts
// Azure Function v4 — HTTP trigger for POST /api/feedback.
// Rewritten after code review (exercício 3.2): fixes all AGENTS.md violations
// and security issues found in the Copilot-generated version.
//
// Changes from original:
//   - as any → Zod schema validation (feedbackRequestSchema)
//   - console.log → pino structured logger
//   - attendantEmail removed from payload and never logged (LGPD / AGENTS.md)
//   - require() dynamic → static import at top of file
//   - CosmosClient instantiated at module level (connection reuse across invocations)
//   - COSMOS_CONNECTION_STRING validated at startup (fail-fast)
//   - InvocationContext added as second parameter
//   - authLevel declared explicitly
//   - response body returns JSON (not plain string 'OK')

import { app, HttpRequest, HttpResponseInit, InvocationContext } from '@azure/functions'
import { CosmosClient } from '@azure/cosmos'
import { ZodError } from 'zod'
import { logger } from '../../shared/logger.js'
import { feedbackRequestSchema } from './validator.js'

// ─── Cosmos client — module level (one instance per worker, not per request) ──

const COSMOS_CONNECTION_STRING = process.env.COSMOS_CONNECTION_STRING
if (!COSMOS_CONNECTION_STRING) {
  // Fail at module load time: a missing connection string is a config error,
  // not a runtime error. Better to crash on startup with a clear message than
  // to fail silently on the first request with a cryptic connection error.
  throw new Error(
    'Missing required environment variable: COSMOS_CONNECTION_STRING. ' +
    'Configure it in local.settings.json (local) or Application Settings (Azure).',
  )
}

const cosmosClient = new CosmosClient(COSMOS_CONNECTION_STRING)
const feedbackContainer = cosmosClient
  .database('novatech')
  .container('feedbacks')

// ─── Handler ──────────────────────────────────────────────────────────────────

export async function feedbackHandler(
  request: HttpRequest,
  context: InvocationContext,
): Promise<HttpResponseInit> {
  const log = logger.child({ invocationId: context.invocationId })

  // Parse request body
  let body: unknown
  try {
    body = await request.json()
  } catch {
    log.warn('Failed to parse request body as JSON')
    return {
      status: 400,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        error: 'validation_error',
        details: [{ field: 'body', message: 'Request body must be valid JSON' }],
      }),
    }
  }

  // Validate with Zod — rejects as any, unknown fields, wrong types
  let validated
  try {
    validated = feedbackRequestSchema.parse(body)
  } catch (error) {
    if (error instanceof ZodError) {
      log.warn({ errors: error.errors }, 'Feedback request validation failed')
      return {
        status: 400,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          error: 'validation_error',
          details: error.errors.map((e) => ({
            field: e.path.join('.'),
            message: e.message,
          })),
        }),
      }
    }
    throw error
  }

  // Build document for Cosmos — attendantEmail deliberately excluded:
  // not needed for feedback analysis, and storing personal data requires
  // explicit LGPD justification and retention policy.
  const feedbackDocument = {
    queryId: validated.queryId,
    rating: validated.rating,
    comment: validated.comment ?? null,
    timestamp: new Date().toISOString(),
  }

  // Persist to Cosmos
  try {
    await feedbackContainer.items.create(feedbackDocument)
  } catch (error) {
    // Log the error details internally, never expose to caller
    log.error({ queryId: validated.queryId, error }, 'Failed to persist feedback to Cosmos')
    return {
      status: 500,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ error: 'internal_error' }),
    }
  }

  // Log success — only non-personal identifiers (queryId, rating)
  // Never log: attendantEmail, comment (may contain PII), any user-identifiable data
  log.info(
    { queryId: validated.queryId, rating: validated.rating },
    'Feedback persisted successfully',
  )

  return {
    status: 200,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ status: 'ok' }),
  }
}

// ─── Function registration ────────────────────────────────────────────────────

app.http('feedback', {
  methods: ['POST'],
  authLevel: 'anonymous', // declared explicitly — never rely on host default
  route: 'feedback',
  handler: feedbackHandler,
})
