// Requests to our own server.
import { errorText, t } from "./i18n.js";

export class ApiError extends Error {
  constructor(code, params, shown) {
    super(code);
    this.code = code;
    this.params = params;
    this.shown = shown;
  }
}

async function call(method, path, body, signal) {
  const isFile = body instanceof FormData;
  let reply;
  try {
    reply = await fetch(path, {
      method, signal, body: isFile || body === undefined ? body : JSON.stringify(body),
      headers: body && !isFile ? { "Content-Type": "application/json" } : {},
    });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new ApiError("closed", {}, t("err.closed"));
  }
  if (reply.ok) return reply;
  const problem = await reply.json().catch(() => ({ code: "unexpected", params: {} }));
  throw new ApiError(problem.code, problem.params, errorText(problem.code, problem.params));
}

const json = (method) => async (path, body, signal) => (await call(method, path, body, signal)).json();
export const get = (path, signal) => json("GET")(path, undefined, signal);
export const post = json("POST");
export const patch = json("PATCH");
export const put = json("PUT");
export const del = json("DELETE");
export const text = async (path) => (await call("GET", path)).text();

export function upload(file, projectId) {
  const form = new FormData();
  form.append("file", file, file.name || "image.png");
  return post(`/api/files${projectId ? `?project_id=${projectId}` : ""}`, form);
}

/** Read an answer as it is written. Reconnects where it stopped if the connection drops. */
export async function watch(messageId, onEvent, signal) {
  let seen = 0;
  for (let attempt = 0; attempt < 5; attempt++) {
    try {
      const reply = await call("GET", `/api/messages/${messageId}/events?start=${seen}`, undefined, signal);
      const reader = reply.body.pipeThrough(new TextDecoderStream()).getReader();
      let rest = "";
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        const lines = (rest + value).split("\n");
        rest = lines.pop();
        for (const line of lines) {
          const event = JSON.parse(line);
          seen++;
          onEvent(event);
          if (event.t === "done" || event.t === "error") return;
        }
      }
    } catch (error) {
      if (signal.aborted || error.code === "not_found") return;
      if (attempt === 4) throw error;
    }
    await new Promise((resolve) => setTimeout(resolve, 700));
  }
}
