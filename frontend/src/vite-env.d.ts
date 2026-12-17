/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Local dev only: Firebase Auth emulator URL, set by docker-compose.emulator.yml. */
  readonly VITE_FIREBASE_AUTH_EMULATOR_URL?: string;
  /** "true" shows the public readiness check (/check); pairs with the backend ENABLE_PUBLIC_READINESS. */
  readonly VITE_ENABLE_PUBLIC_READINESS?: string;
}
