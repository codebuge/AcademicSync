import { createServerClient } from '@supabase/ssr'
import { cookies } from 'next/headers'
import { NextRequest, NextResponse } from 'next/server'

const BACKEND_URL = process.env.BACKEND_URL || process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

// The free backend sleeps when idle and takes up to a minute to wake.
export const maxDuration = 60
const WAIT_MS = 55_000

/** Render answers 502/503 itself while the backend wakes. The app never saw the request, so any method is safe to resend. */
function isWaking(res: Response) {
  const routing = res.headers.get('x-render-routing') ?? ''
  return (res.status === 502 || res.status === 503) && (routing === 'no-deploy' || routing.includes('hibernate'))
}

async function getSupabaseToken(): Promise<string | null> {
  try {
    const cookieStore = await cookies()

    const supabase = createServerClient(
      process.env.NEXT_PUBLIC_SUPABASE_URL!,
      process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!,
      {
        cookies: {
          getAll() {
            return cookieStore.getAll()
          },
          setAll() {
            // Not needed for reading session
          },
        },
      }
    )

    const { data: { session } } = await supabase.auth.getSession()
    return session?.access_token ?? null
  } catch {
    return null
  }
}

async function proxyRequest(request: NextRequest) {
  const { pathname, search } = request.nextUrl

  // Strip trailing slash from BACKEND_URL and handle potential double '/api' prefix
  const cleanBackendUrl = BACKEND_URL.replace(/\/$/, '')
  let cleanPathname = pathname
  if (cleanBackendUrl.endsWith('/api') && pathname.startsWith('/api')) {
    cleanPathname = pathname.substring(4)
  }
  const targetUrl = `${cleanBackendUrl}${cleanPathname}${search}`

  // Get the auth token from Supabase session (server-side cookies)
  const token = await getSupabaseToken()

  // Build headers to forward
  const headers: Record<string, string> = {}

  // Prefer incoming request Authorization header if present, else fallback to token from server cookie
  const incomingAuth = request.headers.get('authorization')
  if (incomingAuth) {
    headers['Authorization'] = incomingAuth
  } else if (token) {
    headers['Authorization'] = `Bearer ${token}`
  }

  // Forward content-type for non-GET requests
  // NOTE: Do NOT set Content-Type for multipart/form-data — the browser-set boundary
  // is embedded in the raw body already; re-setting the header here would mismatch it.
  const contentType = request.headers.get('content-type')
  if (contentType && !contentType.includes('multipart/form-data')) {
    headers['Content-Type'] = contentType
  }

  // Forward accept header
  const accept = request.headers.get('accept')
  if (accept) {
    headers['Accept'] = accept
  }

  // Build fetch options
  const fetchOptions: RequestInit = {
    method: request.method,
    headers,
  }

  // Forward body for non-GET/HEAD requests
  if (request.method !== 'GET' && request.method !== 'HEAD') {
    // For multipart/form-data: forward raw bytes. Content-Type header is intentionally
    // NOT set above, so the backend receives the original Content-Type with correct boundary.
    if (contentType?.includes('multipart/form-data')) {
      fetchOptions.body = await request.arrayBuffer()
      // Re-apply the original Content-Type (with boundary) directly on fetchOptions.headers
      // so the backend can parse the multipart body correctly
      ;(fetchOptions.headers as Record<string, string>)['Content-Type'] = contentType
    } else {
      fetchOptions.body = await request.arrayBuffer()
    }
  }

  try {
    const deadline = Date.now() + WAIT_MS
    fetchOptions.signal = AbortSignal.timeout(WAIT_MS)
    let backendResponse = await fetch(targetUrl, fetchOptions)
    while (isWaking(backendResponse) && Date.now() < deadline) {
      await backendResponse.body?.cancel()
      await new Promise(resolve => setTimeout(resolve, 2000))
      backendResponse = await fetch(targetUrl, fetchOptions)
    }
    if (isWaking(backendResponse)) throw new Error('backend is still waking up')

    // Get response body
    const responseBody = await backendResponse.arrayBuffer()

    // Build response with backend status and headers
    // A 204 must not carry a body, not even an empty one: the constructor throws.
    const response = new NextResponse(backendResponse.status === 204 ? null : responseBody, {
      status: backendResponse.status,
      statusText: backendResponse.statusText,
    })

    // Forward relevant response headers
    const responseContentType = backendResponse.headers.get('content-type')
    if (responseContentType) {
      response.headers.set('Content-Type', responseContentType)
    }

    const cacheControl = backendResponse.headers.get('cache-control')
    if (cacheControl) {
      response.headers.set('Cache-Control', cacheControl)
    }

    return response
  } catch (error) {
    console.error('API proxy error:', error)
    return NextResponse.json(
      { detail: 'Our server is not answering yet. It may be waking up, so please wait a minute and try again.' },
      { status: 502 }
    )
  }
}

export async function GET(request: NextRequest) {
  return proxyRequest(request)
}

export async function POST(request: NextRequest) {
  return proxyRequest(request)
}

export async function PATCH(request: NextRequest) {
  return proxyRequest(request)
}

export async function PUT(request: NextRequest) {
  return proxyRequest(request)
}

export async function DELETE(request: NextRequest) {
  return proxyRequest(request)
}
