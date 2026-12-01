# SARIF schema check, 1 Dec 2026

Output of `build/sarif_schema_check.sh <schema>` on the eight committed packs,
run on 1 Dec 2026 after they were re-packed offline at `a4cbf83`. The schema
file is the OASIS SARIF 2.1.0 JSON schema, downloaded the same day from
`https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/schemas/sarif-schema-2.1.0.json`;
it is not committed. The check says the files are well-formed SARIF. It says
nothing about how a given viewer renders them.

```
schema sha256 c3b4bb2d6093897483348925aaa73af03b3e3f4bd4ca38cef26dcb4212a2682e  jsonschema 4.25.1
acceptance/devnow/pathfuzz.sarif  sha256 4872578e44144cee0f6176544e162e0e51d54b869769d07fa2d82f301377e350  valid
acceptance/logbuf_rm/pathfuzz.sarif  sha256 eaa874ff0e360f9bd5306923685e1359124c851325e94031aa083fc203887ad6  valid
acceptance/logbuf_rm_twin/pathfuzz.sarif  sha256 e420a554e94528ede5f068580a40afa79981057fe78dda6ce2b9e81fef2ac68e  valid
acceptance/ring_rm/pathfuzz.sarif  sha256 e88dbe04d19bb23477adf10fbc10bd290b977705bb1e3f125f9e92984d020e41  valid
acceptance/ring_rm_twin/pathfuzz.sarif  sha256 b07c4c2f7c7918649c0c206e921bcf82c8ca296ec38c44b8160ba76fb3386b73  valid
acceptance/sensor_bin/pathfuzz.sarif  sha256 cbd8000b0d9f74d81a9611db0c3705d7352d6d321b5729900bd69e73efcf48e8  valid
acceptance/sensor_rm/pathfuzz.sarif  sha256 8cf6101da2535d84e47fc4ca70d6cab6cd2963945be575851ba99e72e7db5609  valid
acceptance/sensor_rm_twin/pathfuzz.sarif  sha256 0f21bdeaac3d9def9cd3ccb495ae9939e3fa9b04eaf356f9541dc996b618fe37  valid
```
