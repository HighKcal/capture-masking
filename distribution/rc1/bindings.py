"""DIST-01 additions to the packaged fresh_protocol module (stdlib only)."""


def rc1_frozen_files(method, expected):
    """Verify the portable manifest before binding its keys to this extraction."""
    root = Path(__file__).resolve().parents[2]
    files = read_bound_json(method, expected)['files']
    result = {}
    for name, value in files.items():
        relative = Path(name)
        if relative.is_absolute() or relative.drive or '..' in relative.parts:
            raise ProtocolError('method_path_invalid')
        result[str(root / relative)] = value
    return result


def rc1_ocr_metadata(config):
    """Reconstitute path-valued leaves. Every setting is still compared."""
    root = Path(__file__).resolve().parents[2]
    anchors = {'@assets/': root / 'assets' / 'rapid', '@windows/': Path(os.environ['WINDIR'])}

    def expand(value):
        if isinstance(value, dict):
            return {key: expand(item) for key, item in value.items()}
        if isinstance(value, list):
            return [expand(item) for item in value]
        if isinstance(value, str):
            for prefix, anchor in anchors.items():
                if value.startswith(prefix):
                    return str(anchor / value[len(prefix):])
        return value

    return expand(read_json(config)['metadata'])
