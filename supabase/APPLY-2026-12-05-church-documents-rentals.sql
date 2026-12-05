-- Church documents, PR 2 (M-17): an agreement the office sends to renters.
-- Apply AFTER APPLY-2026-12-05-church-documents.sql. Safe to run twice.
--
-- A document's places say where it shows up beyond its own page: with every
-- room request, in a role's course, and now with rental bookings ("rentals"):
-- the agreement the office sends a renter to sign by e-signature from the
-- booking (church_documents_sign.send_to_renter). Only an agreement goes to
-- renters, so the church's insurance policy or a volunteer covenant never
-- turns up on a rental by accident.

alter table public.church_documents drop constraint if exists church_documents_places;
alter table public.church_documents add constraint church_documents_places
  check (places <@ array['room_requests', 'role_course', 'rentals']::text[]);

alter table public.church_documents drop constraint if exists church_documents_rentals_are_agreements;
alter table public.church_documents add constraint church_documents_rentals_are_agreements
  check (not ('rentals' = any (places)) or kind = 'agreement');
