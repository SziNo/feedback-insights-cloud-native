import { setupServer } from "msw/node";

/** The fake backend. Each test adds the handlers it needs (server.use). */
export const server = setupServer();
