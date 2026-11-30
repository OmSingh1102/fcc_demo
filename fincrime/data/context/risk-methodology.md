---
title: Risk methodology
kind: rules
countries: *
used_by: checks
risk_high: sanctions, true_match, seen_elsewhere, fake_reported, high_risk_country, listed_place
risk_medium: pep, adverse_media, possible_match, open_hit, check_failed
high_risk_countries: PRK, IRN, MMR
sanctions_words: sanction
pep_words: pep
adverse_media_words: adverse
---
How risky a customer is, from what their case shows. The header lines decide; the words below explain them. A customer is High risk when any high factor is present, Medium when a medium one is, else Low. Every case shows its rating, the factors behind it and this entry's version.

Source: written for the demo from common practice; the client's own methodology replaces it.

## High risk
- A sanctions record not cleared, a hit confirmed as a true match, the customer's document on another person's application, an ID reported as fake, a high-risk country, or a sanctioned or prohibited place (Sanctioned and prohibited places: the ID's country, the nationality, the address or the place of birth).

## Medium risk
- A PEP or adverse-media record not cleared, a hit left as a possible match or not decided yet, or a failed ID check.

## High-risk countries
- The jurisdictions under FATF's call for action (North Korea, Iran, Myanmar), as listed in 2025. FATF reviews its lists three times a year: check the current one and update this line with a note.

## How a record is recognised
- sanctions_words, pep_words, adverse_media_words above: a watchlist record whose category holds one of these words is a sanctions, PEP or adverse-media record. The screening vendor names its lists its own way (World-Check: "PEP - Local government", "Sanctions"; another vendor may say SIP or Enforcement): add its words here.
