-- Initialisation du Postgres local (exécuté une seule fois, à la création du volume).

-- Base séparée pour les tests : jamais de tests sur la base de développement
-- ni, a fortiori, sur une base de production.
CREATE DATABASE meetingmind_test OWNER meetingmind;

-- Rôles de l'API publique de Supabase, simulés en local pour que la
-- migration de sécurité (RLS + révocation) et son test soient représentatifs.
CREATE ROLE anon NOLOGIN;
CREATE ROLE authenticated NOLOGIN;
-- Le propriétaire des tables doit pouvoir endosser ces rôles dans les tests.
GRANT anon TO meetingmind;
GRANT authenticated TO meetingmind;
