# APS container identifier scan review

The `generic-api-key` finding at commit `35a7355e912e555929495fec6f30e492fb1f38cf`,
`scripts/aps_ner_vps_admin.py:23`, is a Docker container identifier used to pin the existing API service.
It is not an authentication credential. The bounded VPS observation independently returned the same `docker inspect` Id;
the retained read-only target observation is `a2e518b0a0fbaad774d3f99ba3204022b4047349db2fd28f0722f0f99aac9b4d`.

Only the exact introducing commit, path, rule and line are excepted in `.gitleaksignore`.
The static security contract contains the same fingerprint and replays the entire immutable historical source,
SHA-256 `7321d3d80bc4a8d646f2ff7b53aed31f9ce37d045e40f247b3532a0421ca80cc`,
and the 64-digit hexadecimal identifier line. Future source changes do not inherit a path or rule exception.

The first security scan failed on this non-secret metadata. The exact exception then passed Security at `58a1f33d`.
The subsequent Test run at `4e9bcfe9` correctly rejected an exception not yet listed in the static acceptance contract;
this change synchronizes that exact reviewed fingerprint and adds immutable-byte verification.
All scanners, action pins and strict equality against the reviewed exception set remain enabled.
