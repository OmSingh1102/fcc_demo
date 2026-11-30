---
title: Proof of address
kind: rules
countries: *
used_by: checks
poa_required: yes
poa_max_months: 6
---
What a proof of address must be before a case can close. The header lines decide; the words below explain them, and the AI reading a proof of address is given them.

Source: the client's FinCrime SOP (version 2, August 2026): the definition of a proof of address and Data Confirming; the review meeting with the client's team in November 2026 (a Russian passport holder must prove the address with a document from outside Russia). Written for the demo; not yet reviewed by the client's compliance team.

## What is accepted
- A utility bill, a bank or card statement, a tax or government letter, or a tenancy agreement, showing the customer's name and home address.
- poa_required: no case closes, by itself or by a person, until a proof of address is accepted.
- Issued within the last 6 months (poa_max_months), fully legible, not cropped, in the customer's name.

## Restricted countries
- A proof of address issued in a sanctioned or prohibited country (Sanctioned and prohibited places) is not accepted. The customer is asked for another one, issued elsewhere. A line restricted_countries in the header would give this entry a list of its own instead.
- An ID from a restricted country with a proof of address from a country that is not: the case goes on as usual.
- An ID and a proof of address both from a restricted country: escalated to the PIC.
- The list is the client's own (its screening and sanctions guidance), kept in one entry for every rule that needs it.

## Asked again
- Too old, cropped, illegible or unreadable, not a proof of address, or in another person's name: the customer is asked for a new one, told what to fix (What customers are told: A proof of address we could not accept).
- Signs that it was edited: treated like a fake ID (Escalation, EDD and service levels).
