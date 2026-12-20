alter table public.events enable row level security;
alter table public.fighters enable row level security;
alter table public.event_cards enable row level security;
alter table public.fights enable row level security;

revoke all privileges on table public.events, public.fighters, public.event_cards, public.fights from public, anon, authenticated;
grant select on table public.events, public.fighters, public.event_cards, public.fights to anon, authenticated;

create policy mma_events_public_read on public.events for select to anon, authenticated using (true);
create policy mma_fighters_public_read on public.fighters for select to anon, authenticated using (true);
create policy mma_cards_public_read on public.event_cards for select to anon, authenticated using (true);
create policy mma_fights_public_read on public.fights for select to anon, authenticated using (true);
