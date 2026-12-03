---
title: Spanish and Portuguese names
kind: names
countries: ESP, MEX, ARG, COL, PER, CHL, VEN, ECU, BOL, URY, PRY, GTM, CUB, DOM, BRA, PRT, HND, SLV, NIC, CRI, PAN, PRI, AND, GNQ, AGO, MOZ, CPV, GNB, STP, TLS
used_by: decision
---
Source: ICAO Doc 9303 Part 3 for accents and Ñ in the MRZ; no standard covers the naming customs. Written for the demo from public knowledge; its facts were checked on 3 December 2026 (see CONTEXT_CHECKS.md). Not yet reviewed by compliance.

- Spanish-speaking countries: given name(s), then two surnames, by custom the father's first and the mother's second (María José García López). Spain has let parents choose the order since 1999, so a sibling pair shares one order but two families may differ. Records often keep only the first surname (García), join the two with a hyphen, or put both in the surname field.
- Portuguese and Brazilian names usually put the mother's surname first and the father's last (João Silva Santos: Santos is the father's); a record keeping only the last surname keeps the father's.
- Compound given names (María José, José Luis) are one name: a record may keep only the first part.
- In some Latin American countries a married woman adds de and her husband's surname (Ana López de García); in Spain women keep their own names.
- Particles (de, del, de la, dos, da) may be written apart, joined or dropped: De la Cruz, Delacruz, Cruz.
- Accents and Ñ drop in the MRZ and in many records: Muñoz is MUNOZ.
- Catalan names (Andorra, Catalonia) may join the two surnames with i (Puig i Cadafalch).
- Portuguese-speaking Africa (Angola, Mozambique, Cabo Verde, Guinea-Bissau, São Tomé and Príncipe) and Timor-Leste follow the Portuguese order; Equatorial Guinea the Spanish, often with African given or family names.

## Deciding the name on a hit
The client's verdicts, from its screening guidance, in our words:
- The same names in another order (Lucia Fernanda Ortega against Fernanda Lucia Ortega): can't conclude.
- The customer's name with a surname the record lacks (Lucia Fernanda Ortega Ruiz against Lucia Fernanda Ortega): a name mismatch, the customer's name is the longer one.
- The record with a surname the customer's ID lacks (Lucia Fernanda Ortega against Lucia Fernanda Ortega Ruiz), or the customer keeping only one of the record's surnames (Lucia Fernanda Ruiz against Lucia Fernanda Ortega Ruiz): can't conclude; a surname is often dropped in a country where two are not the custom.
- A different given name (Marta Fernanda Ortega Ruiz against Lucia Fernanda Ortega Ruiz): a name mismatch.
- A married woman keeps her own surnames; civil and public records keep them too.
