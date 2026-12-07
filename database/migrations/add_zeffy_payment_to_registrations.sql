-- Migration: Add Zeffy payment tracking to event registrations
-- Date: December 4, 2026
-- Description: Stores the Zeffy payment a paid-event registration was verified against.
--              A payment can back at most one non-withdrawn registration per event;
--              withdrawing a registration releases its payment for reuse.
-- Applies to: BOTH test and prod schemas
-- Run BEFORE: rpcs/create_pending_event_registration.sql (new signature uses these columns)

-- TEST SCHEMA

ALTER TABLE test.event_registrations
    ADD COLUMN IF NOT EXISTS zeffy_payment_id text,
    ADD COLUMN IF NOT EXISTS payment_verified_at timestamptz;

CREATE UNIQUE INDEX IF NOT EXISTS event_registrations_zeffy_payment_uidx
    ON test.event_registrations (event_id, zeffy_payment_id)
    WHERE zeffy_payment_id IS NOT NULL
      AND status <> 'withdrawn'::public.registration_status;

-- PROD SCHEMA

ALTER TABLE prod.event_registrations
    ADD COLUMN IF NOT EXISTS zeffy_payment_id text,
    ADD COLUMN IF NOT EXISTS payment_verified_at timestamptz;

CREATE UNIQUE INDEX IF NOT EXISTS event_registrations_zeffy_payment_uidx
    ON prod.event_registrations (event_id, zeffy_payment_id)
    WHERE zeffy_payment_id IS NOT NULL
      AND status <> 'withdrawn'::public.registration_status;
