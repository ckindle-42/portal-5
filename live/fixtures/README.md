# live/fixtures

Arm inputs for the live WFE (`live/wfe`), QAT (`live/qat`) and benchmark
(`live/benchmarks`) harnesses. These are corpus data the live arms read at run
time, not pytest fixtures.

## Audio

- `audio/aud-*.wav` — WFE `audio_production` clips, built by
  `live/wfe/suites/build_audio_production.py`. Tracked; `say` output is not
  byte-stable, so generated clips outside this glob are gitignored.
- `sample_two_speakers.wav` — drives QAT `TR-01` (diarized transcription → Word
  doc chain).
  - **Format:** WAV, 16 kHz, mono, ≤30 seconds, ≤500 KB.
  - **Speakers:** 2 distinct voices, alternating turns.
  - **Content:** any English sentences; the test asserts on speaker tokens and
    the presence of a `.docx` artifact, not on transcribed text. Avoid profanity
    and PII — the file is committed.

### Regenerating sample_two_speakers.wav

Three viable recipes; pick whichever has the right tools on hand. Then verify
diarization separates the speakers via the smoke command at the bottom.

**piper + sox** (most reproducible):

    echo "Hello, this is the first speaker. We are testing diarization." | \
      piper --model en_US-amy-medium --output_file /tmp/s1.wav
    echo "Yes, this is the second speaker, responding." | \
      piper --model en_US-ryan-high --output_file /tmp/s2.wav
    echo "First speaker, one more line to confirm." | \
      piper --model en_US-amy-medium --output_file /tmp/s3.wav
    sox /tmp/s1.wav /tmp/s2.wav /tmp/s3.wav -r 16000 -c 1 sample_two_speakers.wav

**coqui-tts** (VCTK speaker bank):

    tts --text "First line."  --speaker_idx 0 --model_name tts_models/en/vctk/vits --out_path /tmp/s1.wav
    tts --text "Second line." --speaker_idx 1 --model_name tts_models/en/vctk/vits --out_path /tmp/s2.wav
    sox /tmp/s1.wav /tmp/s2.wav -r 16000 -c 1 sample_two_speakers.wav

**Recording**: trim, downmix, downsample:

    sox raw.wav -r 16000 -c 1 sample_two_speakers.wav

**macOS say + ffmpeg** (committed version was generated this way):

    say -o /tmp/s1.aiff -v Daniel "Hello, this is the first speaker..."
    say -o /tmp/s2.aiff -v Samantha "Yes, and this is the second speaker..."
    say -o /tmp/s3.aiff -v Daniel "First speaker again..."
    ffmpeg -i /tmp/s1.aiff -ar 16000 -ac 1 /tmp/s1_16k.wav
    ffmpeg -i /tmp/s2.aiff -ar 16000 -ac 1 /tmp/s2_16k.wav
    ffmpeg -i /tmp/s3.aiff -ar 16000 -ac 1 /tmp/s3_16k.wav
    ffmpeg -i "concat:/tmp/s1_16k.wav|/tmp/s2_16k.wav|/tmp/s3_16k.wav" -c copy sample_two_speakers.wav

### Diarization smoke-check (mandatory before commit)

    cp sample_two_speakers.wav ~/AI_Output/uploads/
    curl -F file=@sample_two_speakers.wav \
      http://localhost:8924/v1/audio/transcribe-with-speakers | jq .speaker_count

`speaker_count` must be ≥ 2. If it is 1, increase the voice contrast or
lengthen the file.

## Real-use suites

- `realuse_v1/` — document/code/text uploads for the WFE realuse suite;
  regenerated and checksummed by `live/wfe/suites/build_realuse_v1.py`.
- `realuse_sec_v1/` — defensive-security fixtures (event JSON, log excerpts,
  Sigma/SPL/YARA, compliance excerpts) built by
  `live/wfe/suites/build_realuse_sec_v1.py`.

## Vision and retrieval

- `vision/` — chart, receipt, sign and shape images for the WFE vision suite,
  built by `live/wfe/suites/build_vision_production.py`.
- `rag_eval_corpus/` — retrieval-eval queries and the accepted baseline.

## Scenario specs

- `capability_scenarios.yaml` (with `capability_context/`), `coding_scenarios.yaml`
  and `compliance_scenarios.yaml` — multi-turn scenario specs read by the
  capability probe and the persona-matrix sweep loaders in `tests/lib/`.
