"""Compare real public-API outputs/errors at the empty-input optimization boundary."""
import json
import os
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parent
os.environ.setdefault('ARGOS_CHUNK_TYPE', 'NONE')
os.environ.setdefault('ARGOS_PACKAGES_DIR', str(ROOT/'argos_real_probe_packages'))
os.environ.setdefault('XDG_DATA_HOME', str(ROOT/'argos-test-data'))
os.environ.setdefault('XDG_CONFIG_HOME', str(ROOT/'argos-test-config'))
os.environ.setdefault('XDG_CACHE_HOME', str(ROOT/'argos-test-cache'))
os.environ.setdefault('ARGOS_INTRA_THREADS', '2')
os.environ.setdefault('OMP_NUM_THREADS', '2')
from argostranslate import translate, settings

original_dir = settings.package_data_dir
original_dirs = settings.package_dirs
original_device = settings.device
original_compute_type = settings.compute_type
original_intra_threads = settings.intra_threads
original_inter_threads = settings.inter_threads
original_batch_size = settings.batch_size
original_beam_size = settings.beam_size
model = ROOT/'argos_real_probe_packages/en_fr'
fixtures = ROOT/'argos_empty_error_packages'
for name in ['no_native_model', 'invalid_tokenizer', 'target_prefix']:
    dest = fixtures/name/'en_fr'
    dest.mkdir(parents=True, exist_ok=True)
    metadata = json.loads((model/'metadata.json').read_text())
    if name == 'target_prefix':
        metadata['target_prefix'] = '__fr__'
    (dest/'metadata.json').write_text(json.dumps(metadata))
    if name == 'invalid_tokenizer':
        (dest/'sentencepiece.model').write_bytes(b'not a SentencePiece model')
    elif not (dest/'sentencepiece.model').exists():
        (dest/'sentencepiece.model').symlink_to(model/'sentencepiece.model')
    if name != 'no_native_model' and not (dest/'model').exists():
        (dest/'model').symlink_to(model/'model', target_is_directory=True)

rows=[]
for case in ['missing_source','missing_target','invalid_device','invalid_compute','invalid_intra_threads','invalid_inter_threads','invalid_batch_size','negative_beam_size','no_native_model','invalid_tokenizer','target_prefix']:
    for text in ['', 'Hello world!']:
        settings.package_data_dir = original_dir
        settings.device = original_device
        settings.compute_type = original_compute_type
        settings.intra_threads = original_intra_threads
        settings.inter_threads = original_inter_threads
        settings.batch_size = original_batch_size
        settings.beam_size = original_beam_size
        src,tgt='en','fr'
        if case == 'missing_source': src = 'not-installed-source'
        elif case == 'missing_target': tgt = 'not-installed-target'
        elif case == 'invalid_device': settings.device = 'invalid-device'
        elif case == 'invalid_compute': settings.compute_type = 'invalid-compute'
        elif case == 'invalid_intra_threads': settings.intra_threads = -1
        elif case == 'invalid_inter_threads': settings.inter_threads = -1
        elif case == 'invalid_batch_size': settings.batch_size = -1
        elif case == 'negative_beam_size': settings.beam_size = -1
        else: settings.package_data_dir = fixtures/case
        settings.package_dirs = [settings.package_data_dir]
        translate.get_installed_languages.cache_clear()
        try:
            value=translate.translate(text,src,tgt)
            row={'case':case,'input':text,'value':value,'error':None}
        except Exception as e:
            row={'case':case,'input':text,'value':None,'error':{'type':type(e).__name__,'message':str(e)}}
        rows.append(row)
        print(json.dumps(row,ensure_ascii=False),flush=True)
settings.package_data_dir = original_dir
settings.package_dirs = original_dirs
settings.device = original_device
settings.compute_type = original_compute_type
settings.intra_threads = original_intra_threads
settings.inter_threads = original_inter_threads
settings.batch_size = original_batch_size
settings.beam_size = original_beam_size
translate.get_installed_languages.cache_clear()
if len(sys.argv)>1:
    Path(sys.argv[1]).write_text(json.dumps({'source_file':translate.__file__,'rows':rows},ensure_ascii=False,indent=2)+'\n')
