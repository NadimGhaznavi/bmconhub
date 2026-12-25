-- Apply once to the reviewed BMConHub catalog before recording 64-character IDs.
ALTER TABLE bmconhub.catalog_release
    MODIFY COLUMN git_commit VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL;
