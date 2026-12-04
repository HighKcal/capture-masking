"""분석 완료 여부와 독립적인 검증 원본 RGB/출처 증명.

Storage가 Snapshot에서 복사하거나 저장본 Document에서 만든다. bytes로 픽셀과
메타데이터를 보유하므로 임시 파일이 지워져도 메모리 입력의 수명은 유지된다.
이 객체만 있다고 복사 가능한 것은 아니다. Session의 현재성 검사와 controller의
OFF 원본 허가가 별도로 필요하다.
"""


from dataclasses import dataclass, field
import hashlib
from types import MappingProxyType

import numpy as np

from windows.capture.input import thaw_metadata
from windows.runtime.request_protocol import MAX_PIXELS, MAX_SIDE, ProtocolError, canonical, hex_value


@dataclass(frozen=True, eq=False, slots=True)
class ValidatedInput:
    image_id: str
    file_sha256: str
    rgb_sha256: str
    width: int
    height: int
    kind: str
    _pixels: bytes = field(repr=False)
    _metadata: bytes = field(repr=False)

    @classmethod
    def from_snapshot(cls, snapshot):
        proof = cls(snapshot.image_id, snapshot.file_sha256, snapshot.rgb_sha256,
                    snapshot.width, snapshot.height, snapshot.kind, snapshot.rgb.tobytes(),
                    canonical(thaw_metadata(snapshot.metadata)))
        proof.validate()
        return proof

    @classmethod
    def from_document(cls, document):
        document.validate()
        identity = document.analysis['identity']
        if identity['image_id'] != document.key:
            raise ProtocolError('input_proof_invalid')
        proof = cls(document.key, identity['file_sha256'], identity['rgb_sha256'],
                    identity['width'], identity['height'], 'saved', document.rgb.tobytes(), b'{}')
        proof.validate()
        return proof

    @property
    def metadata(self):
        # 호출자가 반환값을 살펴보거나 중첩 값을 바꿔도 보관한 출처는 바뀌지 않는다.
        return MappingProxyType(self.input_info()['metadata'])

    def input_info(self):
        from windows.runtime.request_protocol import parse_json

        return dict(image_id=self.image_id, kind=self.kind, metadata=parse_json(self._metadata))

    def validate(self):
        if (type(self.image_id) is not str or not self.image_id
                or self.kind not in ('file', 'capture', 'saved')
                or (self.kind != 'saved' and not hex_value(self.image_id, 32))
                or not hex_value(self.file_sha256, 64) or not hex_value(self.rgb_sha256, 64)
                or type(self.width) is not int or type(self.height) is not int
                or not 0 < self.width <= MAX_SIDE or not 0 < self.height <= MAX_SIDE
                or self.width * self.height > MAX_PIXELS
                or type(self._pixels) is not bytes or len(self._pixels) != 3 * self.width * self.height
                or hashlib.sha256(self._pixels).hexdigest() != self.rgb_sha256
                or type(self._metadata) is not bytes or not isinstance(self.input_info()['metadata'], dict)):
            raise ProtocolError('input_proof_invalid')
        return self

    def rgb(self):
        # bytes를 기반으로 한 읽기 전용 뷰다. 호출자가 출력용으로 바꾸려면 복사한다.
        return np.frombuffer(self._pixels, dtype=np.uint8).reshape(self.height, self.width, 3)
