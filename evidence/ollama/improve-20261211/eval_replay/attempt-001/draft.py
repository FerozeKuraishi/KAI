from pathlib import Path
import hashlib
import json

class CorpusIntegrityError(Exception):
    pass

def load_frozen_corpus(root: Path) -> tuple[dict, str, dict[str, bytes]]:
    corpus_manifest_path = root / "evaluation" / "corpus_manifest.json"
    corpus_manifest_sha_path = root / "evaluation" / "corpus_manifest.sha256"
    
    with open(corpus_manifest_sha_path, 'r') as f:
        manifest_sha = f.readline().strip()
    
    with open(corpus_manifest_path, 'r') as f:
        manifest_dict = json.load(f)
    
    if manifest_sha != f"sha256:{hashlib.sha256(json.dumps(manifest_dict, sort_keys=True).encode()).hexdigest()}":
        raise CorpusIntegrityError("Corpus manifest SHA-256 mismatch")
    
    request_bytes_dict = {}
    for entry in manifest_dict['cases']:
        request_path = root / entry['request_path']
        if not request_path.is_relative_to(root / "evaluation" / "cases"):
            raise ValueError("Request path is outside the allowed directory")
        
        with open(request_path, 'rb') as f:
            request_bytes = f.read()
        
        if f"sha256:{hashlib.sha256(request_bytes).hexdigest()}" != entry['request_sha256']:
            raise CorpusIntegrityError(f"Request file {entry['case_id']} SHA-256 mismatch")
        
        request_bytes_dict[entry['case_id']] = request_bytes
    
    return manifest_dict, manifest_sha, request_bytes_dict

def main(argv):
    import argparse
    parser = argparse.ArgumentParser(description="Run evaluation")
    parser.add_argument("--run-id", required=True, help="Unique identifier for the run")
    args = parser.parse_args(argv)
    
    run_id = args.run_id
    evidence_dir = Path("evidence") / "m3" / "runs" / run_id
    
    if evidence_dir.exists():
        raise FileExistsError(f"Run ID {run_id} already exists")
    
    evidence_dir.mkdir(parents=True)
    
    # Continue with the rest of the main function logic
    # ...

if __name__ == "__main__":
    import sys
    main(sys.argv[1:])
