"""Offline coverage inputs bound to complete final reviews, including quarantine.

The original paid-return/context/held-fact derivation is copied unchanged from
the pinned frozen preparer. Only final-sheet selection and exact review replay
are extended. No provider dispatch or review/queue mutation is provided here.
"""
from pathlib import Path

from ingestion.materials_ner import aps_ner_audit as audit
from ingestion.materials_ner.aps_control import read_object
from ingestion.materials_ner.aps_coverage_calibration import provider_output
from ingestion.materials_ner.contract import digest
import aps_ner_acceptance_matrix as checked

POLICY = "aps-final-review-coverage-source/1"
UPSTREAM_PREPARE_SHA256 = "88d9061db91339d90638af012675952da77214ddc833fd426c727203074f67ec"

def select_final(root, batch):
    review_ref, prepared = checked.reference(root, f"state/campaign/review-current/{batch}.json")
    audit_ref, report = checked.reference(root, f"state/campaign/audit-current/{batch}.json")
    folder = (root / "reviews" / batch / report["sheet_sha256"] if "sheet_sha256" in report
              else Path(prepared["sheet_path"]).parent)
    sheet = checked.read(root, folder / "sheet.json", folder.name)
    checked.require(sheet["batch_id"] == batch and sheet["synthetic_only"] is False, "final_source_identity")
    decision = None
    if "sheet_sha256" in report:
        decision = checked.read(root, folder / f"decision-{report['decision_sha256']}.json",
                                report["decision_sha256"])
        checked.require(checked.read(root, folder / "final-decision.json") ==
                        dict(sheet_sha256=digest(sheet), decision_sha256=digest(decision)), "final_source_pointer")
        evaluation = checked.read(root, folder / f"evaluation-{digest(decision)}.json")
        checked.require(evaluation == {k: v for k, v in report.items() if k != "private_handoff"},
                        "final_source_evaluation")
    checked.summarize(sheet, report, decision)
    return sheet, dict(batch_id=batch, sheet_sha256=digest(sheet),
                       audit_reference=audit_ref, prepared_reference=review_ref,
                       source_batch_accepted=report["scientific_acceptance"])

def replay_sheet(root, sheet, selected, replay):
    versions = {None: 1, **{f"aps-source-review-context/{v}": v for v in range(2, 8)}}
    checked.require(sheet.get("review_context_policy") in versions, "unknown_coverage_review_context")
    args = (root, sheet["batch_id"], selected, sheet["coverage"], sheet["sampling"]["limit"],
            versions[sheet.get("review_context_policy")])
    retained = sheet.get("retained_source_quarantines")
    # This is the same strict forwarding used by the real evaluate_review.
    actual = replay(*args, retained) if retained else replay(*args)
    checked.require(actual == sheet, "coverage_final_source_replay_changed")

def prepare(root, *, batch_ids=None, expanded=False):
    """Derive diagnostic inputs from frozen reviews and unchanged paid returns."""
    root = Path(root)
    cases, bindings, exclusions = [], [], []
    extraction_ids = set()
    pointers = sorted((root/'state/campaign/review-current').glob('*.json'))
    if batch_ids is not None:
        requested = set(batch_ids)
        if not requested or not requested <= {p.stem for p in pointers}:
            raise ValueError('coverage_missing_selected_batch')
        pointers = [p for p in pointers if p.stem in requested]
    for pointer in pointers:
        sheet, binding = select_final(root, pointer.stem)
        bindings.append(binding)
        selected = {doi: item['receipts'][0] for doi, item in sheet['coverage'].items()
                    if item['status'] in {'candidates', 'no_target_in_processed_windows'}}
        from ingestion.materials_ner.aps_review import _sheet
        replay_sheet(root, sheet, selected, _sheet)
        from ingestion.materials_ner.aps_transfer import verify_local_batch
        from ingestion.materials_ner.aps_review import _list_packets
        manifest = verify_local_batch(root, sheet['batch_id'])
        for work in (root/'ner/pilot', root/'ner/campaign'):
            packets = _list_packets(work, sheet['batch_id'], manifest['entries'])
            for receipts in packets.values():
                for pin, (path, packet) in receipts.items():
                    if selected.get(packet['doi']) != pin:
                        continue
                    bundle = read_object(work/'bundles'/f"{packet['bundle_sha256']}.json")
                    if digest(bundle) != packet['bundle_sha256']:
                        raise ValueError('coverage_bundle_changed')
                    blocks = {b['id']: b for b in bundle['blocks']}
                    additions = None
                    if packet.get('offline_addition'):
                        additions = read_object(work/'additions'/packet['offline_addition']/'addition.json')
                        if digest(additions) != packet['offline_addition']:
                            raise ValueError('coverage_addition_capsule_changed')
                    for index, attempt in enumerate(packet['attempts']):
                        directory = work/'attempts'/attempt['job_id']
                        body = read_object(directory/'request.json')
                        raw, http = audit.retained_return(directory, body)
                        if http['response_sha256'] != attempt['response_sha256'] or raw['id'] != attempt['response_id']:
                            raise ValueError('coverage_extraction_response_changed')
                        extraction_ids.add(raw['id'])
                        output = provider_output(raw)
                        if additions and str(index) in additions['windows']:
                            from ingestion.materials_ner.aps_candidate_addition import augment_output
                            output = augment_output(output, additions['windows'][str(index)]['additions'])
                        scope = read_object(directory/'scope.json')
                        job = read_object(directory/'job.json')
                        if digest(scope) != job['scope_sha256']:
                            raise ValueError('coverage_scope_changed')
                        context, anchors = [], {}
                        for part in scope['passages']:
                            block = blocks[part['block_id']]
                            anchor = dict(block_id=block['id'], block_sha256=block['sha256'],
                                          start_char=part['start_char'], end_char=part['end_char'])
                            anchors[digest(anchor)] = anchor
                            context.append(dict(**anchor, locator=block['locator'],
                                text=block['text'][part['start_char']:part['end_char']]))
                        base = dict(doi=packet['doi'], original_context=context, anchors=anchors,
                                    extraction_job_id=attempt['job_id'], source_response_sha256=http['response_sha256'])
                        if not output['results'] and (expanded or
                                sheet['coverage'][packet['doi']]['status'] == 'no_target_in_processed_windows'):
                            cases.append(dict(**base, row_id=digest([pin,index,'no_target']),
                                core_to_verify=dict(review_kind='no_target_window',
                                    claim='No primary explicitly numerical measured superconducting Tc in this text window.')))
                        for row in sheet['rows']:
                            if row['packet_sha256'] != pin or row['window'] != index or row['status'] != 'held':
                                continue
                            fact = output['results'][int(row['result_id'][1:])-1]
                            if digest(fact) != row['source_result_sha256']:
                                raise ValueError('coverage_held_fact_changed')
                            if fact.get('origin') != 'measured' and not expanded:
                                exclusions.append(dict(row_id=row['row_id'], doi=row['doi'], origin=fact.get('origin'),
                                    source_result_sha256=digest(fact), holds=row['holds'],
                                    classification='extractor_did_not_claim_primary_measured; remains_quarantined'))
                            else:
                                case = dict(**base, row_id=row['row_id'],
                                    core_to_verify=dict(review_kind='held_candidate', raw_candidate=fact))
                                if row.get('candidate_generation'):
                                    case['candidate_generation'] = row['candidate_generation']
                                cases.append(case)
    if len({c['row_id'] for c in cases}) != len(cases):
        raise ValueError('coverage_duplicate_input_case')
    return dict(diagnostic_source_policy=POLICY, schema='aps-coverage-calibration-input/2' if expanded else 'aps-coverage-calibration-input/1',
                batch_id='coverage:'+digest(bindings),
                source_reviews=bindings, cases=cases, excluded_nonprimary=exclusions,
                extraction_response_ids=sorted(extraction_ids))

