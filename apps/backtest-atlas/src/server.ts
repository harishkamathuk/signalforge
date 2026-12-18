import { configuration, connectedResearch } from './research/connected.server';
import { allowedSession, privateResponse } from './research/privacy.server';
import { renderErrorPage } from "./lib/error-page";

type ServerEntry = {
  fetch: (request: Request, env: unknown, ctx: unknown) => Promise<Response> | Response;
};

let serverEntryPromise: Promise<ServerEntry> | undefined;

function researchEnvironment(request: Request, env: unknown): unknown {
  // Nitro v3 attaches Cloudflare bindings to the request runtime; its
  // custom server entry is not necessarily the Worker fetch entry.
  if ('runtime' in request) {
    const runtime = request.runtime;
    if (typeof runtime === 'object' && runtime !== null && 'cloudflare' in runtime) {
      const cloudflare = runtime.cloudflare;
      if (typeof cloudflare === 'object' && cloudflare !== null && 'env' in cloudflare) {
        return cloudflare.env;
      }
    }
  }
  return env;
}

async function getServerEntry(): Promise<ServerEntry> {
  if (!serverEntryPromise) {
    serverEntryPromise = import("@tanstack/react-start/server-entry").then(
      (m) => (m.default ?? m) as ServerEntry,
    );
  }
  return serverEntryPromise;
}

export default {
  async fetch(request: Request, env: unknown, ctx: unknown) {
    try {
      const bindings = researchEnvironment(request, env);
      const url = new URL(request.url);
      const config = configuration(bindings);
      const authentic = config.success && config.data.SF335_CONNECTED_MODE === 'authentic';
      const requested = url.searchParams.getAll('mode').includes('connected-authentic');
      if (url.pathname.startsWith('/api/research/')) {
        return await privateResponse(await connectedResearch(request, bindings));
      }
      if (authentic || requested || (typeof bindings === 'object' && bindings !== null &&
          'SF335_CONNECTED_MODE' in bindings && bindings.SF335_CONNECTED_MODE === 'authentic') ||
          (typeof process !== 'undefined' && process.env['SF335_CONNECTED_MODE'] === 'authentic')) {
        const alias = config.success && config.data.SF335_CONNECTED_STUDY_ALIAS;
        if (!authentic || !alias || !allowedSession(request, alias, config.data.SF335_CONNECTED_BROWSER_ORIGIN)) {
          return await privateResponse(new Response('TRANSPORT_DENIED', { status: 403 }));
        }
        // Never serialize an explicit selection into SSR or hydration state.
        const shellHeaders = new Headers(request.headers);
        // SSR receives only the fixed canonical browser origin, not proxy input.
        for (const name of request.headers.keys()) {
          if (name.startsWith('x-forwarded-') || name === 'forwarded') shellHeaders.delete(name);
        }
        const shell = new Request(config.data.SF335_CONNECTED_BROWSER_ORIGIN + '/?mode=connected-authentic', { headers: shellHeaders });
        const response = await (await getServerEntry()).fetch(shell, env, ctx);
        if (response.status !== 200) throw new Error('SSR_UNAVAILABLE');
        return await privateResponse(response, config.data.SF335_LOCAL_TIMING_EXCEPTION === 'owner-private-v1');
      }
      const response = await (await getServerEntry()).fetch(request, env, ctx);
      if (response.status >= 500) throw new Error('SSR_UNAVAILABLE');
      return response;
    } catch {
      return privateResponse(new Response(renderErrorPage(), {
        status: 500, headers: { 'content-type': 'text/html; charset=utf-8' },
      }));
    }
  },
};
