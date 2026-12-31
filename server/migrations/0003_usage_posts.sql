-- X bills per post returned, so its ledger rows record posts instead of tokens.
ALTER TABLE usage_ledger ADD COLUMN posts_read INTEGER;
