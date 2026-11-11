"""Adapter for pysubs2's numeric final-line loss in SRT/WebVTT."""


def load_subtitle_text(text,format_):
    import re
    import pysubs2
    if format_ in {'srt','vtt'}:
        # SubripFormat.prepare_text strips a final digit-only line as if it
        # were the next cue index, even at EOF. A removable unknown HTML tag
        # keeps that line from being mistaken for an index. The normal parser
        # removes the tag; no marker is stored in an event or output file.
        text=text+'\n<opencut-reader-eof>'
    subs=pysubs2.SSAFile.from_string(text,format_=format_)
    if format_ in {'srt','vtt'} and subs:
        subs[-1].text=re.sub(r'(?:\\N|[\r\n])+$','',subs[-1].text)
    return subs
