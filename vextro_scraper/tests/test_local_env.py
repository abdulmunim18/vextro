import os

from vextro_scraper.local_env import load_local_env


def test_file_values_fill_only_unset_variables(tmp_path, monkeypatch):
    env_file = tmp_path / '.env'
    env_file.write_text(
        '# proxies\nPROXY_ENABLED=true\nPROXY_LIST_FILE="D:/x/proxies.txt"\n'
        'export VEXTRO_T_EXPORTED=1\nVEXTRO_T_SET=from_file\nnot a setting\nVEXTRO_T_PASS=a#b=c\n',
        encoding='utf-8',
    )
    for name in ('PROXY_ENABLED', 'PROXY_LIST_FILE', 'VEXTRO_T_EXPORTED', 'VEXTRO_T_PASS'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('VEXTRO_T_SET', 'from_terminal')

    loaded = load_local_env(env_file)

    assert loaded == ['PROXY_ENABLED', 'PROXY_LIST_FILE', 'VEXTRO_T_EXPORTED', 'VEXTRO_T_PASS']
    assert os.environ['PROXY_LIST_FILE'] == 'D:/x/proxies.txt'
    assert os.environ['VEXTRO_T_PASS'] == 'a#b=c'
    assert os.environ['VEXTRO_T_SET'] == 'from_terminal'
    for name in loaded:
        monkeypatch.delenv(name)


def test_missing_file_or_empty_setting_reads_nothing(tmp_path, monkeypatch):
    assert load_local_env(tmp_path / 'none.env') == []
    monkeypatch.setenv('VEXTRO_SCRAPER_ENV_FILE', '')
    assert load_local_env() == []
