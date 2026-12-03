import math
import re


def make_clip(title, start, end, **extra):
    return {
        'title': title, 'start': round(start, 3), 'end': round(end, 3),
        'original': [round(start, 3), round(end, 3)], 'origin': 'manual',
        'score': None, 'reason': '', 'excerpt': '', 'ratio': 'original', 'tracking': False,
        'subject': 'auto', 'focus': 0.5, 'captions': True, 'overrides': {}, 'layers': [],
        'style': {'preset': 'impact', 'font': 'Arial', 'size': 5.5, 'color': '#ffffff',
                  'highlight': '#d9fb75', 'background': '#15151b', 'position': 'bottom', 'box': False},
        **extra,
    }


def merge_ranges(ranges):
    merged = []
    for start, end in sorted(ranges):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(end, merged[-1][1])
        else:
            merged.append([start, end])
    return merged


def allowed_ranges(duration, includes, excludes):
    if any(not 0 <= start < end <= duration + 0.001 for start, end in [*includes, *excludes]):
        raise ValueError('Informe intervalos válidos dentro do vídeo.')
    ranges = merge_ranges(includes or [(0, duration)])
    for cut_start, cut_end in merge_ranges(excludes):
        parts = []
        for start, end in ranges:
            if cut_end <= start or cut_start >= end:
                parts.append([start, end])
                continue
            if start < cut_start:
                parts.append([start, cut_start])
            if cut_end < end:
                parts.append([cut_end, end])
        ranges = parts
    return ranges


def manual_clips(duration, mode, count, length, includes, excludes, ranges, lengths):
    filled = []
    if mode == 'ranges':
        if not ranges:
            raise ValueError('Adicione pelo menos um intervalo.')
        spans = allowed_ranges(duration, includes, excludes)
        for start, end in ranges:
            if end - start < 0.1 or not any(left <= start < end <= right + 0.001 for left, right in spans):
                raise ValueError('Cada corte precisa ter pelo menos 0,1 s e ficar em uma faixa permitida.')
            filled.append((start, end))
    else:
        spans = allowed_ranges(duration, includes, excludes)
        durations = lengths or [length] * count
        span_index = 0
        cursor = spans[0][0] if spans else 0
        for size in durations:
            while span_index < len(spans) and cursor + size > spans[span_index][1] + 0.001:
                span_index += 1
                if span_index < len(spans):
                    cursor = spans[span_index][0]
            if span_index == len(spans):
                raise ValueError(f'As faixas comportam {len(filled)} de {len(durations)} cortes com as durações solicitadas.')
            end = min(cursor + size, spans[span_index][1])
            filled.append((cursor, end))
            cursor = end
    return [make_clip(f'Corte {index:02d}', start, end) for index, (start, end) in enumerate(filled, 1)]


NUMBER_WORDS = {'um': 1, 'uma': 1, 'dois': 2, 'duas': 2, 'três': 3, 'tres': 3, 'quatro': 4,
                'cinco': 5, 'seis': 6, 'sete': 7, 'oito': 8, 'nove': 9, 'dez': 10,
                'onze': 11, 'doze': 12, 'treze': 13, 'quatorze': 14, 'catorze': 14, 'quinze': 15,
                'dezesseis': 16, 'dezessete': 17, 'dezoito': 18, 'dezenove': 19, 'vinte': 20, 'trinta': 30,
                'quarenta': 40, 'cinquenta': 50, 'sessenta': 60}
NUMBER = r'(?:\d+(?:[.,]\d+)?|' + '|'.join(NUMBER_WORDS) + ')'
UNIT = r'(?:segundos?|minutos?|s|min)'


def number(token):
    return NUMBER_WORDS[token] if token in NUMBER_WORDS else float(token.replace(',', '.'))


def duration_value(token, unit):
    return number(token) * (60 if unit.startswith('min') else 1)


def interpret_request(prompt, count, target, maximum):
    message = prompt.lower()
    subjects = r'cortes?|trechos?|momentos?|clipes?|v[ií]deos?|dicas?|frases?|partes?|explica(?:ção|ções)|histórias?|opini(?:ão|ões)|relatos?|piadas?|respostas?|depoimentos?'
    requested_count = re.search(rf'\b({NUMBER})\s+(?:(?:dos|das)\s+)?(?:melhores\s+)?(?:{subjects})\b', message)
    if count is None:
        count = int(number(requested_count[1])) if requested_count else 5
    times = list(re.finditer(rf'\b({NUMBER})\s*({UNIT})\b', message))
    duration_focused = bool(times or target is not None)
    duration_range = re.search(rf'\b(entre|de)\s+({NUMBER})\s*({UNIT})?\s*(e|a|até)\s+({NUMBER})\s*({UNIT})\b', message)
    minimum = None
    explicit_limit = None
    parsed_target = None
    if duration_range and (duration_range[1] == 'entre' or duration_range[4] != 'e'):
        _, low, low_unit, _, high, high_unit = duration_range.groups()
        minimum = duration_value(low, low_unit or high_unit)
        explicit_limit = duration_value(high, high_unit)
        parsed_target = (minimum + explicit_limit) / 2
    elif times:
        match = times[0]
        parsed_target = duration_value(match[1], match[2])
        if len(times) > 1 and match[2].startswith('min') and not times[1][2].startswith('min'):
            between = message[match.end():times[1].start()].strip()
            if between in ('', 'e'):
                parsed_target += number(times[1][1])
        prefix = message[max(0, match.start() - 32):match.start()]
        if re.search(r'(?:até|máximo(?:\s+de)?|menos\s+de|não\s+mais\s+(?:de|que))\s*$', prefix):
            explicit_limit = parsed_target
            parsed_target *= 0.8
        if re.search(r'(?:pelo\s+menos|mínimo(?:\s+de)?|a\s+partir\s+de)\s*$', prefix):
            minimum = parsed_target
    if maximum is None:
        maximum = explicit_limit if explicit_limit is not None else min(3600, (target or parsed_target or 45) * 1.22)
    target = min(target or parsed_target or 45, maximum)
    minimum = minimum if minimum is not None else max(0.4, min(5, target * 0.25))
    if not 1 <= count <= 250 or not 0.4 <= minimum <= target <= maximum <= 3600 or not math.isfinite(maximum):
        raise ValueError('Use de 1 a 250 cortes e durações de 1 a 3.600 segundos.')
    return {'prompt': prompt, 'count': count, 'target': target, 'minimum': minimum,
            'maximum': maximum, 'duration_focused': duration_focused}
