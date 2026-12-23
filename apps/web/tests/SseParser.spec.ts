import { describe, expect, it } from 'vitest'
import { createSseChatParser, type SseChatEvent } from '@/utils/sseParser'

describe('createSseChatParser (WEB-P1-1)', () => {
  const encoder = new TextEncoder()

  it('surfaces SSE event: error with message payload instead of silently swallowing it', () => {
    const parser = createSseChatParser('AI request failed')
    const events: SseChatEvent[] = []

    parser.push(
      encoder.encode('event: error\ndata: {"message":"Upstream rate limit exceeded"}\n\n'),
      (evt) => events.push(evt)
    )
    parser.flush((evt) => events.push(evt))

    expect(events).toEqual([{ type: 'error', message: 'Upstream rate limit exceeded' }])
  })

  it('resets current event name on empty line and handles both evt.error and plain-text error', () => {
    const parser = createSseChatParser('Fallback error')
    const events: SseChatEvent[] = []

    parser.push(
      encoder.encode(
        [
          'event: error',
          'data: plain backend error',
          '',
          'data: {"delta":"正常回复"}',
          '',
          'data: {"error":"Provider timeout"}',
          ''
        ].join('\r\n') + '\r\n'
      ),
      (evt) => events.push(evt)
    )
    parser.flush((evt) => events.push(evt))

    expect(events).toEqual([
      { type: 'error', message: 'plain backend error' },
      { type: 'delta', text: '正常回复' },
      { type: 'error', message: 'Provider timeout' }
    ])
  })

  it('flushes multibyte UTF-8 characters split across chunks and trailing line without final newline at EOF', () => {
    const parser = createSseChatParser('Fallback error')
    const events: SseChatEvent[] = []

    // Split a 3-byte Chinese UTF-8 character across chunk boundary AND omit trailing newline
    const fullBytes = encoder.encode('data: {"text":"教案"}\ndata: {"delta":"完成"}')
    const splitPoint = encoder.encode('data: {"text":"教').length - 1

    parser.push(fullBytes.subarray(0, splitPoint), (evt) => events.push(evt))
    parser.push(fullBytes.subarray(splitPoint), (evt) => events.push(evt))
    parser.flush((evt) => events.push(evt))

    expect(events).toEqual([
      { type: 'delta', text: '教案' },
      { type: 'delta', text: '完成' }
    ])
  })

  it('uses fallback message when event: error has empty JSON error/message fields', () => {
    const parser = createSseChatParser('AI request failed')
    const events: SseChatEvent[] = []

    parser.push(encoder.encode('event: error\ndata: {}\n\n'), (evt) => events.push(evt))
    parser.flush((evt) => events.push(evt))

    expect(events).toEqual([{ type: 'error', message: 'AI request failed' }])
  })

  it('emits structured done event with repetitionHalted, messageId, and modelName (X-P1-16)', () => {
    const parser = createSseChatParser('AI request failed')
    const events: SseChatEvent[] = []

    parser.push(
      encoder.encode(
        [
          'event: delta',
          'data: {"text":"部分内容"}',
          '',
          'event: done',
          'data: {"message_id":"m-1","model_name":"qwen-max","repetition_halted":true}',
          '',
          'event: done',
          'data: {"message_id":"m-2","repetition_halted":false}',
          ''
        ].join('\n') + '\n'
      ),
      (evt) => events.push(evt)
    )
    parser.flush((evt) => events.push(evt))

    expect(events).toEqual([
      { type: 'delta', text: '部分内容' },
      { type: 'done', repetitionHalted: true, messageId: 'm-1', modelName: 'qwen-max' },
      { type: 'done', repetitionHalted: false, messageId: 'm-2' }
    ])
  })
})
