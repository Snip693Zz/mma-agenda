create table public.events (
  id text primary key,
  org text not null,
  title text not null,
  event_date date not null,
  place text not null default '',
  official boolean not null default false,
  url text not null default '',
  official_card_url text,
  box_url text,
  note text not null default '',
  verified date,
  extra jsonb not null default '{}'::jsonb check (jsonb_typeof(extra) = 'object'),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index events_date_idx on public.events(event_date);

create table public.fighters (
  name text primary key,
  record text not null default '',
  url text not null default '',
  source text not null default '',
  note text not null default '',
  nc integer check (nc is null or nc >= 0),
  nc_source text,
  compare_url text,
  extra jsonb not null default '{}'::jsonb check (jsonb_typeof(extra) = 'object'),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table public.event_cards (
  event_id text not null references public.events(id) on delete cascade,
  position integer not null check (position >= 0),
  name text not null,
  start_at timestamptz,
  level text not null default 'secondary' check (level in ('official', 'confirmed', 'secondary')),
  source text not null default '',
  extra jsonb not null default '{}'::jsonb check (jsonb_typeof(extra) = 'object'),
  primary key (event_id, position)
);

create table public.fights (
  event_id text not null,
  card_position integer not null,
  position integer not null check (position >= 0),
  fighter_a text not null check (length(btrim(fighter_a)) > 0),
  fighter_b text not null check (length(btrim(fighter_b)) > 0),
  primary key (event_id, card_position, position),
  foreign key (event_id, card_position) references public.event_cards(event_id, position) on delete cascade,
  check (fighter_a <> fighter_b)
);
comment on table public.fighters is 'Fiches de palmarès disponibles : ne représente pas tous les participants. Aucun palmarès ne doit être inventé pour compléter cette table.';
comment on table public.fights is 'Les noms sont conservés même en absence de fiche fighters. La position correspond à l’ordre de la source, pas à un horaire individuel.';

alter table public.events enable row level security;
alter table public.fighters enable row level security;
alter table public.event_cards enable row level security;
alter table public.fights enable row level security;

revoke all privileges on table public.events, public.fighters, public.event_cards, public.fights from public, anon, authenticated;
grant select, insert, update, delete on table public.events, public.fighters, public.event_cards, public.fights to service_role;
