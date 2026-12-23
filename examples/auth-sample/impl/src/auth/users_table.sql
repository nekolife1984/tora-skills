-- Implements: PDATA-USER-001 @users
CREATE TABLE users (
    id bigint PRIMARY KEY,
    email varchar(255) NOT NULL,
    password_hash varchar(255) NOT NULL,
    failed_count integer NOT NULL DEFAULT 0,
    locked_until timestamptz
);
CREATE UNIQUE INDEX idx_users_email ON users (email);
