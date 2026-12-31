import Keycloak from "keycloak-js";
import { customerMembership } from "./customer-membership";

const intent = "storefront.signup.pending";
const marker = "storefront.customer.session";
let initialization: Promise<Keycloak> | undefined;

async function initialize() {
  const url = process.env.NEXT_PUBLIC_KEYCLOAK_URL;
  const realm = process.env.NEXT_PUBLIC_KEYCLOAK_REALM;
  const clientId = process.env.NEXT_PUBLIC_KEYCLOAK_CLIENT_ID;
  if (!url || !realm || !clientId) throw new Error("Customer sign-in unavailable");
  const client = new Keycloak({ url, realm, clientId });
  const previous = sessionStorage.getItem(marker);
  const signup = sessionStorage.getItem(intent);
  sessionStorage.removeItem(intent);
  await client.init({
    pkceMethod: "S256", checkLoginIframe: false,
    ...(previous && { onLoad: "check-sso" as const }),
  });
  if (previous && (!client.authenticated || previous !== sessionIdentity(client))) {
    sessionStorage.removeItem(marker);
    client.clearToken();
  }
  const provider = client.tokenParsed?.identity_provider;
  if (client.authenticated && client.token &&
      ((signup === "google" && provider === "google") || (signup === "register" && !provider))) {
    await customerMembership(client.token, true);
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

export async function signInCustomer(path: "/login" | "/checkout", method: "email" | "register" | "google" | "google-login", email?: string) {
  const client = await provider();
  sessionStorage.removeItem(marker);
  if (method === "email" || method === "google-login") sessionStorage.removeItem(intent);
  else sessionStorage.setItem(intent, method);
  const redirectUri = window.location.origin + path;
  try {
    await client.login({ redirectUri, prompt: "login",
      loginHint: email,
      ...((method === "google" || method === "google-login") && { idpHint: "google" }),
      ...(method === "register" && { action: "register" }),
    });
  } catch (error) {
    sessionStorage.removeItem(intent);
    throw error;
  }
}

export async function createStoreAccount() {
  const client = await provider();
  const identity = sessionIdentity(client);
  if (!identity || !await customerMembership(await customerAccessToken(), true)) return false;
  sessionStorage.setItem(marker, identity);
  return true;
}

export async function signOutCustomer() {
  const client = await provider();
  sessionStorage.removeItem(marker);
  await client.logout({ redirectUri: window.location.origin + "/" });
}


export async function customerName() {
  const claims = (await provider()).idTokenParsed;
  return claims?.name || claims?.preferred_username || "";
}
