import { createServer, loadConfigFromFile, type ViteDevServer } from "vite";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import fixtures from "./test/fixtures.json";

/** What the service sends. The generator takes it from the service itself. */
const SERVICE: Record<string, string> = fixtures.security_headers;
const POLICY = "Content-Security-Policy";

/** The types of Node are not installed. This is the one field that is read here. */
interface Received { headers: Record<string, string | undefined> }

const rules = (policy: string | null) => (policy ?? "").split("; ");
const address = (server: ViteDevServer) => server.resolvedUrls!.local[0]!;

describe("the development server", () => {
  let service: ViteDevServer;
  let server: ViteDevServer;

  beforeAll(async () => {
    // Stands in for the service and answers with what reached it.
    service = await createServer({
      configFile: false, logLevel: "silent", cacheDir: "node_modules/.vite-test/service", server: { port: 0 },
      plugins: [{
        name: "echo",
        configureServer: ({ middlewares }) => {
          middlewares.use("/api", (request, response) => {
            const { host, origin } = (request as unknown as Received).headers;
            response.end(JSON.stringify({ host, origin }));
          });
        },
      }],
    });
    await service.listen();

    // The real configuration on a free port, with the stand-in behind the proxy. A cache of its own
    // leaves a running development server alone.
    const file = await loadConfigFromFile({ command: "serve", mode: "development" }, "vite.config.ts");
    const config = file!.config;
    const proxy = JSON.stringify(config.server!.proxy);
    expect(proxy).toContain("http://127.0.0.1:8000");
    server = await createServer({
      ...config, configFile: false, logLevel: "silent", cacheDir: "node_modules/.vite-test/page",
      server: {
        ...config.server, port: 0,
        proxy: JSON.parse(proxy.replace("http://127.0.0.1:8000", address(service).slice(0, -1))),
      },
    });
    await server.listen();
  });
  afterAll(() => Promise.all([server.close(), service.close()]));

  it.each([
    ["the page", ""],
    ["the page under another address", "cases/CASE-01"],
    ["a module", "src/main.tsx"],
    ["a style sheet", "src/styles.css"],
    ["a picture", "src/mark.svg"],
  ])("sends %s with the headers of the service", async (_name, path) => {
    const answer = await fetch(address(server) + path, { headers: { Accept: "text/html,*/*" } });
    expect(answer.status).toBe(200);
    for (const [name, value] of Object.entries(SERVICE))
      if (name !== POLICY) expect(answer.headers.get(name), name).toBe(value);
    expect(rules(answer.headers.get(POLICY))).toEqual(
      rules(SERVICE[POLICY]!).filter((rule) => !rule.startsWith("default-src ")),
    );
  });

  it("refuses every frame, and so does the preview of a build", () => {
    const { server: development, preview } = server.config;
    for (const headers of [SERVICE, development.headers!, preview.headers!]) {
      expect(headers["X-Frame-Options"]).toBe("DENY");
      expect(rules(headers[POLICY] as string)).toContain("frame-ancestors 'none'");
    }
  });

  it("passes on the Host that the browser sent, or the service would refuse every write", async () => {
    const origin = address(server).slice(0, -1);
    const answer = await fetch(`${origin}/api/cases`, { method: "POST", headers: { Origin: origin } });
    expect(await answer.json()).toEqual({ host: new URL(origin).host, origin });
  });
});
