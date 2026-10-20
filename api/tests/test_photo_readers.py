from api.blocks import BLOCKS, PHOTO_SOURCES
from pipeline.photo_readers import PHOTO_READERS


def test_every_photo_reader_gets_extract_and_translate_blocks():
    for reader in PHOTO_READERS:
        extract = BLOCKS[f"extract_{reader.key}_image"]
        translate = BLOCKS[f"translate_{reader.key}_image"]
        assert extract.depends_on == ("condition",)
        assert translate.depends_on == (extract.id,)
        assert extract.short_label == reader.label
    assert len(PHOTO_SOURCES) == len(PHOTO_READERS)
