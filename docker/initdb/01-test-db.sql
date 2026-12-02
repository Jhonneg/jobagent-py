-- A separate database for the integration tests, so they never touch your real data.
CREATE DATABASE jobagent_test;
\connect jobagent_test
CREATE EXTENSION IF NOT EXISTS vector;
