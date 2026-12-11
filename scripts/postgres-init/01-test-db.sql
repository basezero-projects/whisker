-- Create a dedicated test database so pytest's Postgres suite never touches
-- the dev schema.
CREATE DATABASE whisker_test;
GRANT ALL PRIVILEGES ON DATABASE whisker_test TO whisker;
