-- Copies the four tables into a second database. It is the answer key that verify.sql
-- compares against, so it is kept out of the binary log and FLASHBACK cannot touch it.
SET sql_log_bin = 0;
CREATE OR REPLACE DATABASE snapshot;
CREATE TABLE snapshot.customers   AS SELECT * FROM shop.customers;
CREATE TABLE snapshot.accounts    AS SELECT * FROM shop.accounts;
CREATE TABLE snapshot.orders      AS SELECT * FROM shop.orders;
CREATE TABLE snapshot.order_items AS SELECT * FROM shop.order_items;
