---
title: Accepted documents
kind: rules
countries: *
used_by: checks
accepted_documents: Passport, National ID card, Driving licence, Residence permit, Aadhaar card, PAN card, Voter ID, Other identity document
---
The identity documents the client accepts. The header line decides; the words below explain it. An ID of a type not on the list is not rejected by the console: it goes to a person, who decides or asks the customer for an accepted one, and the console never closes it by itself. A country may have its own list (a new entry with its code, accepted_documents for that country): its list then decides for its customers.

Source: a stand-in that accepts every type the reader knows, until the client sends its Internal Library (the documents it accepts, by country, with their specimens). Not yet reviewed by the client's compliance team.

## How to change it
- Take a type off the line to stop accepting it everywhere.
- For one country, add an entry with that country's code and its own accepted_documents line.
- The types are the reader's: Passport, National ID card, Driving licence, Residence permit, Aadhaar card, PAN card, Voter ID, Other identity document.
