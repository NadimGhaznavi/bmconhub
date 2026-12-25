CREATE DATABASE IF NOT EXISTS bmconhub CHARACTER SET utf8mb4;
USE bmconhub;

CREATE TABLE IF NOT EXISTS catalog_image (
    repository VARCHAR(255) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    description TEXT NOT NULL,
    owner VARCHAR(255) NOT NULL DEFAULT '',
    notes TEXT NOT NULL
) ENGINE=InnoDB;

-- Independent of optional image descriptions. A tag has one recorded publication;
-- the same digest can legitimately be published under several release tags.
CREATE TABLE IF NOT EXISTS catalog_release (
    repository VARCHAR(255) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    tag VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    digest CHAR(71) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    github_project VARCHAR(255) NOT NULL,
    git_commit VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    runbook_path VARCHAR(1024) NOT NULL,
    PRIMARY KEY (repository, tag),
    INDEX (digest)
) ENGINE=InnoDB;
