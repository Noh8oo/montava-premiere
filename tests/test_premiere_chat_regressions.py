"""Regression tests for the Premiere conversational editing entry point."""
import pytest
from opencut.core import chat_editor, llm


@pytest.fixture(autouse=True)
def clean_sessions():
    chat_editor._sessions.clear()
    yield
    chat_editor._sessions.clear()


def test_arabic_request_reaches_provider_and_returns_action(monkeypatch):
    captured = {}
    def respond(**kwargs):
        captured.update(kwargs)
        return llm.LLMResponse(text='خطة القص جاهزة.\n```action\n{"action":"/silence","params":{}}\n```')
    monkeypatch.setattr(llm, 'query_llm', respond)
    result = chat_editor.chat('arabic', 'احذف السكتات', filepath='D:/media/interview {take 1}.mp4', clip_info={'duration': 12})
    assert captured['prompt'] == 'احذف السكتات'
    assert 'D:/media/interview {take 1}.mp4' in captured['system_prompt']
    assert result['actions'] == [{'action': '/silence', 'params': {}}]


def test_followup_preserves_conversation(monkeypatch):
    prompts = []
    def respond(**kwargs):
        prompts.append(kwargs['prompt'])
        return llm.LLMResponse(text='Ready to review.')
    monkeypatch.setattr(llm, 'query_llm', respond)
    chat_editor.chat('followup', 'Remove pauses')
    chat_editor.chat('followup', 'Also add captions')
    assert 'Remove pauses' in prompts[-1]
    assert 'Also add captions' in prompts[-1]


def test_provider_error_cannot_become_an_edit(monkeypatch):
    monkeypatch.setattr(llm, 'query_llm', lambda **kwargs: llm.LLMResponse(
        text='```action\n{"action":"/silence","params":{}}\n```', error='Provider timed out'))
    result = chat_editor.chat('error', 'Edit this')
    assert result['actions'] == []
    assert result['error'] == 'Provider timed out'
