# 가져다 쓴 코드

## hwpx-skill

- 출처: https://github.com/jkf87/hwpx-skill
- 라이선스: MIT
- 공개용 문서의 빈 패키지 구조는 같은 프로젝트의 templates/base를 사용합니다.
- 가져온 곳(복사해 고쳐 씀, `hwpx_io.py`):
  - `scripts/finalize_hwpx.py`의 줄 배치 캐시(`<hp:linesegarray>`) 지우기(`LINESEG_RE`, `strip_linesegarray_from_bytes`)
  - `scripts/validate.py`의 hwpx 구조 검사(필수 파일, mimetype 값·첫 항목·무압축, XML 올바름). 외부 패키지(lxml) 없이 표준 라이브러리 `xml`로 바꿨다
  - `scripts/fill_hwpx.py`·`hwpx_helpers.py`의 지침: 글을 바꾼 문단의 줄 배치 캐시를 지우고, ZIP은 mimetype을 첫 항목으로 무압축 저장

MIT License

Copyright (c) hwpx-skill authors (https://github.com/jkf87/hwpx-skill)

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
