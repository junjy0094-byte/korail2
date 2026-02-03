# 코레일 취소표 자동 예약 프로그램

KTX, ITX 등 코레일 열차의 취소표가 발생하면 자동으로 예약하는 프로그램입니다.

## 설치

```bash
# 의존성 설치
pip install requests six PyCryptodome
```

## 사용법

### 1. 설정 파일 생성

`config_example.json`을 복사하여 `config.json`을 만들고 정보를 입력합니다.

```bash
cp config_example.json config.json
```

### 2. 설정 파일 수정

```json
{
    "korail_id": "회원번호 또는 이메일 또는 010-xxxx-xxxx",
    "korail_pw": "비밀번호",

    "dep": "서울",
    "arr": "부산",
    "date": "20260215",

    "time": "060000",
    "time_from": "070000",
    "time_to": "120000",

    "train_type": "KTX",
    "train_numbers": [],

    "passengers": {
        "adult": 1,
        "child": 0,
        "senior": 0,
        "toddler": 0
    },

    "reserve_option": "GENERAL_FIRST",
    "interval": 3,
    "max_attempts": 0,

    "telegram": {
        "token": "",
        "chat_id": ""
    }
}
```

### 3. 실행

```bash
python auto_reservation.py --config config.json
```

## 설정 옵션 설명

| 옵션 | 설명 | 예시 |
|------|------|------|
| `korail_id` | 코레일 회원번호, 이메일, 또는 전화번호 | `"12345678"` |
| `korail_pw` | 비밀번호 | `"password"` |
| `dep` | 출발역 | `"서울"` |
| `arr` | 도착역 | `"부산"` |
| `date` | 날짜 (YYYYMMDD) | `"20260215"` |
| `time` | 검색 시작 시간 (HHMMSS) | `"060000"` |
| `time_from` | 희망 출발 시간 시작 | `"070000"` |
| `time_to` | 희망 출발 시간 끝 | `"120000"` |
| `train_type` | 열차 종류 | `"KTX"`, `"ALL"` |
| `train_numbers` | 특정 열차 번호 (빈 배열 = 전체) | `["101", "103"]` |
| `passengers` | 승객 수 | `{"adult": 2, "child": 1}` |
| `reserve_option` | 좌석 옵션 | `"GENERAL_FIRST"` |
| `interval` | 조회 간격 (초) | `3` |
| `max_attempts` | 최대 시도 횟수 (0=무제한) | `0` |
| `telegram` | 텔레그램 알림 설정 | 아래 참조 |

### 열차 종류 (train_type)

- `KTX`: KTX, KTX-산천
- `SAEMAEUL`: 새마을호
- `MUGUNGHWA`: 무궁화호
- `ITX_SAEMAEUL`: ITX-새마을
- `ITX_CHEONGCHUN`: ITX-청춘
- `ALL`: 전체 (기본값)

### 좌석 옵션 (reserve_option)

- `GENERAL_FIRST`: 일반실 우선 (기본값)
- `GENERAL_ONLY`: 일반실만
- `SPECIAL_FIRST`: 특실 우선
- `SPECIAL_ONLY`: 특실만

## 텔레그램 알림 설정

1. [@BotFather](https://t.me/BotFather)에서 봇을 생성하고 토큰을 받습니다.
2. [@userinfobot](https://t.me/userinfobot)에서 본인의 chat_id를 확인합니다.
3. 설정 파일에 입력합니다:

```json
"telegram": {
    "token": "123456789:ABCdefGHIjklMNOpqrsTUVwxyz",
    "chat_id": "123456789"
}
```

## 주의사항

- 예약 성공 후 반드시 **코레일톡 앱**에서 결제를 완료해야 합니다.
- 결제 기한 내에 결제하지 않으면 예약이 자동 취소됩니다.
- 너무 짧은 조회 간격은 서버에 부담을 줄 수 있습니다. (권장: 3초 이상)

## 라이선스

이 프로그램은 [korail2](https://github.com/carpedm20/korail2) 라이브러리를 기반으로 합니다.
