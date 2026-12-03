import bisect
import math
import subprocess
from collections import Counter

from .media import ffmpeg
from .store import MODELS


SAMPLE_RATE = 5


def detections(cv, frame, detector, cascade, hog, sample):
    gray = cv.cvtColor(frame, cv.COLOR_BGR2GRAY)
    if detector:
        _, faces = detector.detect(frame)
        if faces is not None:
            return [(list(map(int, face[:4])), (face[10:12] + face[12:14]) / 2, 'face') for face in faces]
    else:
        faces = cascade.detectMultiScale(gray, 1.13, 4, minSize=(24, 24))
        if len(faces):
            return [(box, (box[0] + box[2] * 0.5, box[1] + box[3] * 0.75), 'face') for box in faces]
    if sample % (SAMPLE_RATE * 2) == 0 and min(gray.shape) >= 128:
        people, _ = hog.detectMultiScale(frame, winStride=(8, 8), padding=(8, 8), scale=1.08)
        return [(box, None, 'person') for box in people]
    return []


def track_video(source, media, folder, context):
    import cv2 as cv
    import numpy as np

    cv.setNumThreads(2)
    factor = 384 / max(media['width'], media['height'])
    width, height = max(4, round(media['width'] * factor)), max(4, round(media['height'] * factor))
    model_path = MODELS / 'yunet.onnx'
    # Load from memory so Windows paths with accents work with OpenCV as well.
    detector = cv.FaceDetectorYN.create('onnx', model_path.read_bytes(), b'', (width, height), 0.72) if model_path.exists() else None
    cascade = cv.CascadeClassifier(cv.data.haarcascades + 'haarcascade_frontalface_default.xml')
    hog = cv.HOGDescriptor()
    hog.setSVMDetector(cv.HOGDescriptor_getDefaultPeopleDetector())
    sample = 0
    people, sightings = {}, []
    was_selected = None
    command = [ffmpeg(), '-hide_banner', '-loglevel', 'warning', '-nostdin', '-i', str(source),
               '-map', f"0:{media['video_stream']}", '-an', '-sn',
               '-vf', f'fps={SAMPLE_RATE},scale={width}:{height}', '-pix_fmt', 'bgr24',
               '-threads:v', '1', '-f', 'rawvideo', 'pipe:1']
    with context.log_file.open('ab') as log:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=log)
        try:
            while True:
                context.check()
                raw = process.stdout.read(width * height * 3)
                if len(raw) != width * height * 3:
                    break
                frame = np.frombuffer(raw, dtype=np.uint8).reshape(height, width, 3)
                current = {}
                for (x, y, w, h), mouth, kind in detections(cv, frame, detector, cascade, hog, sample):
                    x0, x1, y0, y1 = max(0, x), min(width, x + w), max(0, y), min(height, y + h)
                    patch = frame[y0:y1, x0:x1]
                    if not patch.size:
                        continue
                    center = ((x + w * 0.5) / width, (y + h * (0.50 if kind == 'face' else 0.36)) / height)
                    histogram = cv.calcHist([cv.cvtColor(patch, cv.COLOR_BGR2HSV)], [0, 1], None, [12, 8], [0, 180, 0, 256])
                    histogram = cv.normalize(histogram, None, norm_type=cv.NORM_L1)
                    matches = []
                    for identity, person in people.items():
                        age = sample - person['sample']
                        if identity in current or age > 40:
                            continue
                        old_x, old_y = person['center']
                        distance = math.hypot(center[0] - old_x, center[1] - old_y)
                        appearance = cv.compareHist(person['histogram'], histogram, cv.HISTCMP_BHATTACHARYYA)
                        cost = distance + 0.18 * appearance + 0.035 * (person['kind'] != kind)
                        if distance < (0.20 if age < 8 else 0.12) and cost < 0.26:
                            matches.append((cost, identity))
                    identity = min(matches)[1] if matches else str(len(people) + 1)
                    person = people.setdefault(identity, {'count': 0, 'first': sample / SAMPLE_RATE, 'motion': 0})
                    lip = None
                    if mouth is not None:
                        mx, my = map(int, mouth)
                        patch_lip = frame[max(0, my - h//9):min(height, my + h//8), max(0, mx - w//4):min(width, mx + w//4)]
                        if patch_lip.size:
                            lip = cv.resize(cv.cvtColor(patch_lip, cv.COLOR_BGR2GRAY), (20, 10)).astype(np.float32)
                            lip -= lip.mean()
                    if lip is not None and person.get('lip') is not None and sample - person['sample'] <= 2:
                        movement = float(np.mean(np.abs(lip - person['lip']))) / 40
                        person['motion'] = 0.57 * person['motion'] + 0.43 * min(movement, 1)
                    else:
                        person['motion'] *= 0.6
                    if person['count'] == 0 or (kind == 'face' and person.get('kind') == 'person'):
                        cv.imencode('.jpg', patch)[1].tofile(str(folder / f'person-{identity}.jpg'))
                    person.update(center=center, histogram=histogram, lip=lip, sample=sample,
                                  kind=kind, count=person['count'] + 1, size=w*h/(width*height))
                    current[identity] = [round(center[0], 4), round(center[1], 4)]
                for identity, person in people.items():
                    keep = 2 if person['kind'] == 'face' else SAMPLE_RATE * 2
                    if sample - person['sample'] <= keep and identity not in current:
                        current[identity] = [round(value, 4) for value in person['center']]
                if current:
                    selected = max(current, key=lambda identity: min(0.35, people[identity]['motion']) * 2
                                   + min(0.25, people[identity]['size']) + (0.13 if identity == was_selected else 0)
                                   + (0.12 if people[identity]['kind'] == 'face' else 0))
                    was_selected = selected
                    sightings.append([sample, selected, current])
                sample += 1
                if sample % (SAMPLE_RATE * 2) == 0:
                    context.update(min(97, sample / SAMPLE_RATE / media['duration'] * 96), 'Detectando pessoas e movimentos')
            if process.wait():
                raise RuntimeError('Não foi possível decodificar o vídeo para rastreamento. Consulte o log.')
        finally:
            if process.poll() is None:
                process.kill()
            process.wait()
            process.stdout.close()
    prevalence = Counter(identity for _, _, current in sightings for identity in current)
    visible = sorted(prevalence, key=lambda identity: (-prevalence[identity], int(identity)))
    return {'rate': SAMPLE_RATE, 'samples': sightings,
            'people': [{'id': identity, 'first': people[identity]['first'], 'seconds': round(prevalence[identity] / SAMPLE_RATE, 1)}
                       for identity in visible if prevalence[identity] >= 3][:40]}


def crop_commands(path, tracking, clip, media, crop_width, crop_height):
    samples = tracking['samples']
    if not samples:
        return False
    rate = tracking['rate']
    start_index = bisect.bisect_left(samples, (clip['start'] - 1) * rate, key=lambda item: item[0])
    end_index = bisect.bisect_right(samples, clip['end'] * rate, key=lambda item: item[0])
    subject = clip['subject']
    width, height = max(2, media['width'] // 2 * 2), max(2, media['height'] // 2 * 2)
    def position(center):
        x, y = center
        return (max(0, min(width - crop_width, x * width - crop_width/2)),
                max(0, min(height - crop_height, y * height - crop_height * 0.43)))

    points = []
    last_subject = -math.inf
    for frame, selected, current in samples[start_index:end_index]:
        center = current.get(subject)
        if center:
            last_subject = frame
        elif subject == 'auto' or frame - last_subject > rate:
            center = current.get(selected)
        if center:
            points.append((max(0, frame / rate - clip['start']), position(center)))
    if not points:
        return False
    if points[0][0] > 0:
        points.insert(0, (0, points[0][1]))
    knots = []
    for stamp, goal in points:
        if not knots or stamp - knots[-1][0] < 0.001:
            if not knots:
                knots.append((stamp, goal))
            continue
        last_time, (last_x, last_y) = knots[-1]
        elapsed = stamp - last_time
        alpha = 1 - math.exp(-elapsed / 0.3)
        limit = max(crop_width, crop_height) * 0.65 * elapsed
        def smooth(previous, target):
            shift = (target - previous) * alpha
            return previous + max(-limit, min(limit, shift))
        knots.append((stamp, (smooth(last_x, goal[0]), smooth(last_y, goal[1]))))
    commands = []
    for index, (stamp, coords) in enumerate(knots):
        next_stamp, next_coords = knots[index + 1] if index + 1 < len(knots) else (stamp, coords)
        expressions = []
        for axis, start, end in zip('xy', coords, next_coords):
            expression = f'{start:.3f}'
            if next_stamp > stamp:
                expression += f'+({end-start:.3f})*(t-{stamp:.5f})/{next_stamp-stamp:.5f}'
            expressions.append(f'crop@subject {axis} {expression}')
        commands.append(f'{stamp:.5f} ' + ', '.join(expressions) + ';')
    path.write_text('\n'.join(commands), encoding='ascii')
    return True
