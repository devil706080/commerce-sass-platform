import Keycloak from "keycloak-js";
import { customerMembership } from "./customer-membership";

const marker = "storefront.customer.session";
let initialization: Promise<Keycloak> | undefined;

async function initialize() {
  const url = process.env.NEXT_PUBLIC_KEYCLOAK_URL;
  const realm = process.env.NEXT_PUBLIC_KEYCLOAK_REALM;
  const clientId = process.env.NEXT_PUBLIC_KEYCLOAK_CLIENT_ID;
  if (!url || !realm || !clientId) throw new Error("Customer sign-in unavailable");
  const client = new Keycloak({ url, realm, clientId });
  const previous = sessionStorage.getItem(marker);
  await client.init({
    pkceMethod: "S256", checkLoginIframe: false,
    ...(previous && { onLoad: "check-sso" as const }),
  });
  if (previous && (!client.authenticated || previous !== sessionIdentity(client))) {
    sessionStorage.removeItem(marker);
    client.clearToken();
  }
  return client;
}

function sessionIdentity(client: Keycloak) {
  const claims = client.tokenParsed;
  return claims?.sub && claims.sid ? JSON.stringify([claims.iss, claims.sub, claims.sid]) : null;
}

function provider() {
  initialization ??= initialize().catch(error => { initialization = undefined; throw error; });
  return initialization;
}

export async function customerSession() {
  const client = await provider();
  if (!client.authenticated) return "guest" as const;
  await client.updateToken(30).catch(() => client.clearToken());
  if (!client.token) {
    sessionStorage.removeItem(marker);
    return "guest" as const;
  }
  const allowed = await customerMembership(client.token);
  const identity = sessionIdentity(client);
  if (allowed && identity) sessionStorage.setItem(marker, identity);
  else sessionStorage.removeItem(marker);
  return allowed ? "ready" as const : "denied" as const;
}

export async function customerAccessToken() {
  const client = await provider();
  await client.updateToken(30);
  if (!client.token) throw new Error("Sign in to continue.");
  return client.token;
}

export async function signInCustomer(path: "/login" | "/checkout") {
  const client = await provider();
  await client.login({ redirectUri: window.location.origin + path, prompt: "login" });
}

export async function signOutCustomer() {
  const client = await provider();
  sessionStorage.removeItem(marker);
  await client.logout({ redirectUri: window.location.origin + "/" });
}

export async function customerProfile() {
  if (await customerSession() !== "ready") return null;
  const claims = (await provider()).idTokenParsed;
  return { name: claims?.name || claims?.preferred_username, email: claims?.email };
}
