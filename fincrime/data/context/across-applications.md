---
title: Seen in another application
kind: fraud
countries: *
used_by: checks
compares: number
min_number: 5
---
Source: the console's own rule (one identity document belongs to one person), written for the demo; not yet reviewed by compliance.

One identity document belongs to one person. When the same document turns up on another person's application, one of the two is not who it says it is. A vendor that checks one ID at a time cannot see this; the console holds every application, so every new ID is compared with the others.

## What is compared
- **number**: the same document type, issuing country and document number. With the same name and date of birth it is the same person applying again: noted on both cases, nothing flagged. With another name or another date of birth it is one document for two people: flagged.

## What happens when it is flagged
- The new case goes to a person and never closes by itself: under the client's process (Escalation, EDD and service levels: fraud_action escalate, or reject then review) the escalation PIC, as a suspected fake; otherwise an analyst. It is not rejected by itself and the customer is not asked for a new photo: either application may be the genuine one, and the customer must not be tipped off.
- The case names the other application, so the analyst looks at both.
- The earlier application, while it is open, gets the same flag. A closed one is not reopened by itself: its page says a later application used its document, and the analyst decides whether to reopen it.

## Why it matters
- Synthetic identities: a real document number with a made-up name or date of birth.
- A customer's lost or stolen document used by someone else.

## Not compared yet
- Pictures. A picture fingerprint cannot tell a re-saved copy of one ID from two genuine documents of the same type, which share one layout. The same face under two names needs a face-matching service.

## How long a number must be
- min_number above: a document number shorter than this (spaces and dashes removed) is not compared: too short to belong to one document only.
