-- AI-59: perceptual hash (64-bit dHash, 16 hex chars) per delivery photo, nullable: undecodable or flat images
-- have none. Used only to add a fraud signal (near-duplicate of another order's photo or of a catalog photo),
-- which sends the order to a human. RLS on photos already covers the new column.
insert into daraji_admin.schema_steps (step_no, name, ddl) values
(110, 'photos_phash', $ddl$
alter table %1$I.photos add column if not exists phash text check (phash ~ '^[0-9a-f]{16}$');
$ddl$)
on conflict (step_no) do nothing;

select daraji_admin.upgrade_all();
