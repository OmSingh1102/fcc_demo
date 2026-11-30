---
title: US company records (state registers)
kind: company
countries: USA
document: Company register extract, Certificate of incorporation
used_by: reader, checks
reader_note: a US company is registered by its state, not nationally: a state's business entity record or certificate prints the entity's name, its entity (file) number, the filing type (domestic or foreign limited liability company, corporation, partnership), the original filing or formation date, the status (Active, Dissolved, Revoked, Forfeited), the registered agent with the agent's address, and its filings (articles of organization or incorporation, annual reports, name changes); a sole proprietorship is not on it.
owner_threshold: 25
register_screenshot: yes
---
Source: the client's screening and sanctions guidance (seen November 2026), in our words, and the US states' public business registers. Written for the demo; not yet reviewed by the client's compliance team.

## What a state's register shows
- The entity's name, any trade (DBA) and former names, its entity number, the filing type, the formation or registration date, the status, the registered agent and the agent's address, and its filings, which can be downloaded (articles of organization or incorporation, annual reports).
- Each state keeps its own register (its Secretary of State, or a corporations division): what it shows differs from state to state.
- A business that was never incorporated (a sole proprietorship, a trade name only) is not on any register: finding nothing proves nothing.

## Searching it to decide a hit
- The client's analysts search the register when more is needed to decide a hit on a US company: the state from the company's address in the client's own system, then that state's business search, searched with "contains" or "all" and without the legal ending (LLC, Ltd, Co), so no record is missed.
- The register's entity is the customer when the name and the address match; when the address differs, when the agent or an authorised signatory the client knows is listed.
- The formation date, the trade and former names and the filings then help decide the hit: a year of incorporation that differs is a weak reason (Deciding a watchlist hit).
- register_screenshot: a search cited on a decision is kept with a screenshot of the register's page, attached before the hit is closed or escalated.
- Reading the registers by API (all fifty states) needs an account with a vendor; until then the analyst searches and keeps the screenshot here.

## Owners
- US rules identify each owner of 25% or more, and one person with significant control (owner_threshold).
