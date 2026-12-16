"""Run outside Blender, in the isolated pose environment."""
import argparse
import json
from pathlib import Path


def detect(image):
    import mediapipe as mp
    import numpy as np
    from PIL import Image, ImageOps
    rgb = np.asarray(ImageOps.exif_transpose(Image.open(image)).convert('RGB'))
    with mp.solutions.pose.Pose(static_image_mode=True, model_complexity=1,
                                min_detection_confidence=0.5) as model:
        result = model.process(rgb)
    if not result.pose_landmarks:
        return {'detected': False, 'landmarks': []}
    pts = [[float(p.x), float(p.y), float(p.z), float(p.visibility)]
           for p in result.pose_landmarks.landmark]
    critical = (11, 12, 23, 24, 25, 26, 27, 28)
    good = all(pts[i][3] >= 0.45 and -0.05 <= pts[i][0] <= 1.05
               and -0.05 <= pts[i][1] <= 1.05 for i in critical)
    return {'detected': good, 'landmarks': pts if good else [],
            'reason': '' if good else 'Full-body landmarks not reliable'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('image')
    parser.add_argument('output')
    args = parser.parse_args()
    Path(args.output).write_text(json.dumps(detect(args.image)), encoding='utf-8')
