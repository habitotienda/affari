-- Chatbot de Affari. Ejecutar en Supabase > SQL Editor (el servidor también crea las tablas al arrancar).
CREATE TABLE IF NOT EXISTS chat_cache (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  normalized_question TEXT NOT NULL UNIQUE, answer TEXT NOT NULL, model_used TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), hits INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS user_usage (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, date TEXT NOT NULL, plan TEXT NOT NULL,
  messages_used INTEGER NOT NULL DEFAULT 0, tokens_used INTEGER NOT NULL DEFAULT 0,
  own_messages INTEGER NOT NULL DEFAULT 0, own_tokens INTEGER NOT NULL DEFAULT 0, UNIQUE (user_id, date));
CREATE TABLE IF NOT EXISTS user_api_keys (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
  provider TEXT NOT NULL, encrypted_key TEXT NOT NULL, updated_at TEXT NOT NULL);
ALTER TABLE user_usage ADD COLUMN IF NOT EXISTS product_adds INTEGER NOT NULL DEFAULT 0;
-- RLS sin políticas: las claves públicas (anon) no pueden leer nada; solo el servidor.
ALTER TABLE chat_cache ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_usage ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_api_keys ENABLE ROW LEVEL SECURITY;
