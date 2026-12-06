ALTER TABLE test.events
ADD COLUMN meeting_link TEXT NULL,
ADD COLUMN meeting_password TEXT NULL;

ALTER TABLE prod.events
ADD COLUMN meeting_link TEXT NULL,
ADD COLUMN meeting_password TEXT NULL;
