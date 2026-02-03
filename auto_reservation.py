# -*- coding: utf-8 -*-
"""
코레일 취소표 자동 예약 프로그램
KTX/SRT 등 열차의 취소표가 발생하면 자동으로 예약하는 프로그램입니다.

사용법:
    python auto_reservation.py --config config.json

설정 파일 (config.json) 예시는 config_example.json을 참고하세요.
"""

import argparse
import json
import sys
import time
import signal
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any

# korail2 라이브러리 import
from korail2 import (
    Korail,
    AdultPassenger,
    ChildPassenger,
    SeniorPassenger,
    ToddlerPassenger,
    TrainType,
    ReserveOption,
    KorailError,
    NoResultsError,
    SoldOutError,
    NeedToLoginError,
)


class ColorPrint:
    """콘솔 컬러 출력 헬퍼"""
    COLORS = {
        'red': '\033[91m',
        'green': '\033[92m',
        'yellow': '\033[93m',
        'blue': '\033[94m',
        'magenta': '\033[95m',
        'cyan': '\033[96m',
        'reset': '\033[0m',
        'bold': '\033[1m',
    }

    @classmethod
    def print(cls, msg: str, color: str = 'reset', bold: bool = False):
        prefix = cls.COLORS.get('bold', '') if bold else ''
        color_code = cls.COLORS.get(color, cls.COLORS['reset'])
        print(f"{prefix}{color_code}{msg}{cls.COLORS['reset']}")


class TelegramNotifier:
    """텔레그램 알림 발송"""

    def __init__(self, token: str, chat_id: str):
        self.token = token
        self.chat_id = chat_id
        self.enabled = bool(token and chat_id)

    def send(self, message: str) -> bool:
        if not self.enabled:
            return False

        try:
            import requests
            url = f"https://api.telegram.org/bot{self.token}/sendMessage"
            data = {
                "chat_id": self.chat_id,
                "text": message,
                "parse_mode": "HTML"
            }
            response = requests.post(url, data=data, timeout=10)
            return response.status_code == 200
        except Exception as e:
            ColorPrint.print(f"[텔레그램 오류] {e}", 'red')
            return False


class KorailAutoReservation:
    """코레일 취소표 자동 예약 클래스"""

    TRAIN_TYPES = {
        'KTX': TrainType.KTX,
        'SAEMAEUL': TrainType.SAEMAEUL,
        'MUGUNGHWA': TrainType.MUGUNGHWA,
        'ITX_SAEMAEUL': TrainType.ITX_SAEMAEUL,
        'ITX_CHEONGCHUN': TrainType.ITX_CHEONGCHUN,
        'ALL': TrainType.ALL,
    }

    RESERVE_OPTIONS = {
        'GENERAL_FIRST': ReserveOption.GENERAL_FIRST,
        'GENERAL_ONLY': ReserveOption.GENERAL_ONLY,
        'SPECIAL_FIRST': ReserveOption.SPECIAL_FIRST,
        'SPECIAL_ONLY': ReserveOption.SPECIAL_ONLY,
    }

    def __init__(self, config_path: str):
        self.config = self._load_config(config_path)
        self.korail: Optional[Korail] = None
        self.telegram: Optional[TelegramNotifier] = None
        self.running = True
        self.reserved = False
        self.attempt_count = 0

        # 시그널 핸들러 등록 (Ctrl+C 처리)
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)

    def _signal_handler(self, signum, frame):
        """종료 시그널 처리"""
        ColorPrint.print("\n\n프로그램을 종료합니다...", 'yellow', bold=True)
        self.running = False

    def _load_config(self, config_path: str) -> Dict[str, Any]:
        """설정 파일 로드"""
        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                config = json.load(f)

            # 필수 설정 검증
            required_fields = ['korail_id', 'korail_pw', 'dep', 'arr', 'date']
            for field in required_fields:
                if field not in config:
                    raise ValueError(f"필수 설정 '{field}'가 없습니다.")

            return config
        except FileNotFoundError:
            ColorPrint.print(f"설정 파일을 찾을 수 없습니다: {config_path}", 'red')
            sys.exit(1)
        except json.JSONDecodeError as e:
            ColorPrint.print(f"설정 파일 JSON 파싱 오류: {e}", 'red')
            sys.exit(1)

    def _setup_telegram(self):
        """텔레그램 알림 설정"""
        telegram_config = self.config.get('telegram', {})
        self.telegram = TelegramNotifier(
            token=telegram_config.get('token', ''),
            chat_id=telegram_config.get('chat_id', '')
        )
        if self.telegram.enabled:
            ColorPrint.print("[텔레그램] 알림이 활성화되었습니다.", 'cyan')

    def _create_passengers(self) -> List:
        """승객 목록 생성"""
        passengers_config = self.config.get('passengers', {'adult': 1})
        passengers = []

        if passengers_config.get('adult', 0) > 0:
            passengers.append(AdultPassenger(passengers_config['adult']))
        if passengers_config.get('child', 0) > 0:
            passengers.append(ChildPassenger(passengers_config['child']))
        if passengers_config.get('senior', 0) > 0:
            passengers.append(SeniorPassenger(passengers_config['senior']))
        if passengers_config.get('toddler', 0) > 0:
            passengers.append(ToddlerPassenger(passengers_config['toddler']))

        if not passengers:
            passengers = [AdultPassenger(1)]

        return passengers

    def _get_train_type(self) -> str:
        """열차 종류 가져오기"""
        train_type_str = self.config.get('train_type', 'ALL').upper()
        return self.TRAIN_TYPES.get(train_type_str, TrainType.ALL)

    def _get_reserve_option(self) -> str:
        """예약 옵션 가져오기"""
        option_str = self.config.get('reserve_option', 'GENERAL_FIRST').upper()
        return self.RESERVE_OPTIONS.get(option_str, ReserveOption.GENERAL_FIRST)

    def _is_target_train(self, train) -> bool:
        """대상 열차인지 확인"""
        # 열차 번호 필터
        target_train_numbers = self.config.get('train_numbers', [])
        if target_train_numbers and train.train_no not in target_train_numbers:
            return False

        # 시간대 필터
        time_from = self.config.get('time_from', '000000')
        time_to = self.config.get('time_to', '235959')

        if not (time_from <= train.dep_time <= time_to):
            return False

        return True

    def _format_train_info(self, train) -> str:
        """열차 정보 포맷팅"""
        dep_time = f"{train.dep_time[:2]}:{train.dep_time[2:4]}"
        arr_time = f"{train.arr_time[:2]}:{train.arr_time[2:4]}"
        date_str = f"{train.dep_date[4:6]}/{train.dep_date[6:8]}"

        seats = []
        if train.has_special_seat():
            seats.append("특실")
        if train.has_general_seat():
            seats.append("일반실")
        seat_info = ", ".join(seats) if seats else "매진"

        return f"[{train.train_type_name}] {train.train_no}호 {date_str} {train.dep_name}→{train.arr_name} ({dep_time}~{arr_time}) [{seat_info}]"

    def login(self) -> bool:
        """코레일 로그인"""
        ColorPrint.print("\n코레일 로그인 중...", 'cyan')

        try:
            self.korail = Korail(
                self.config['korail_id'],
                self.config['korail_pw'],
                auto_login=False
            )

            if self.korail.login():
                ColorPrint.print(f"로그인 성공! (회원: {self.korail.name})", 'green', bold=True)
                return True
            else:
                ColorPrint.print("로그인 실패. ID/PW를 확인해주세요.", 'red')
                return False
        except Exception as e:
            ColorPrint.print(f"로그인 오류: {e}", 'red')
            return False

    def search_trains(self, include_no_seats: bool = True) -> List:
        """열차 검색"""
        passengers = self._create_passengers()
        train_type = self._get_train_type()

        dep = self.config['dep']
        arr = self.config['arr']
        date = self.config['date']
        time = self.config.get('time', '000000')

        try:
            trains = self.korail.search_train_allday(
                dep=dep,
                arr=arr,
                date=date,
                time=time,
                train_type=train_type,
                passengers=passengers,
                include_no_seats=include_no_seats
            )
            return trains
        except NoResultsError:
            return []
        except NeedToLoginError:
            ColorPrint.print("세션 만료. 재로그인...", 'yellow')
            if self.login():
                return self.search_trains(include_no_seats)
            return []

    def reserve_train(self, train) -> Optional[Any]:
        """열차 예약"""
        passengers = self._create_passengers()
        option = self._get_reserve_option()

        try:
            reservation = self.korail.reserve(
                train=train,
                passengers=passengers,
                option=option
            )
            return reservation
        except SoldOutError:
            return None
        except NeedToLoginError:
            ColorPrint.print("세션 만료. 재로그인...", 'yellow')
            if self.login():
                return self.reserve_train(train)
            return None
        except KorailError as e:
            ColorPrint.print(f"예약 오류: {e}", 'red')
            return None

    def notify(self, message: str, is_success: bool = False):
        """알림 발송"""
        color = 'green' if is_success else 'yellow'
        ColorPrint.print(message, color, bold=is_success)

        if self.telegram:
            emoji = "" if is_success else ""
            self.telegram.send(f"{emoji} {message}")

    def print_status(self):
        """현재 상태 출력"""
        now = datetime.now().strftime("%H:%M:%S")
        dep = self.config['dep']
        arr = self.config['arr']
        date = self.config['date']
        formatted_date = f"{date[4:6]}/{date[6:8]}"

        time_from = self.config.get('time_from', '000000')
        time_to = self.config.get('time_to', '235959')
        time_range = f"{time_from[:2]}:{time_from[2:4]}~{time_to[:2]}:{time_to[2:4]}"

        status_msg = f"[{now}] {formatted_date} {dep}→{arr} ({time_range}) 조회 중... (시도: {self.attempt_count})"

        # 같은 줄에 업데이트
        sys.stdout.write(f"\r{status_msg}                    ")
        sys.stdout.flush()

    def run(self):
        """메인 실행 루프"""
        # 설정 정보 출력
        self._print_config_info()

        # 텔레그램 설정
        self._setup_telegram()

        # 로그인
        if not self.login():
            sys.exit(1)

        # 검색 간격 (초)
        interval = self.config.get('interval', 3)
        max_attempts = self.config.get('max_attempts', 0)  # 0 = 무제한

        ColorPrint.print(f"\n취소표 모니터링을 시작합니다. (간격: {interval}초)", 'cyan', bold=True)
        ColorPrint.print("종료하려면 Ctrl+C를 누르세요.\n", 'yellow')

        # 시작 알림
        self.notify(f"취소표 모니터링 시작: {self.config['dep']}→{self.config['arr']} ({self.config['date']})")

        while self.running and not self.reserved:
            self.attempt_count += 1

            # 최대 시도 횟수 체크
            if max_attempts > 0 and self.attempt_count > max_attempts:
                ColorPrint.print(f"\n\n최대 시도 횟수({max_attempts})에 도달했습니다.", 'yellow')
                break

            self.print_status()

            try:
                # 열차 검색 (매진된 열차 포함)
                trains = self.search_trains(include_no_seats=True)

                if not trains:
                    time.sleep(interval)
                    continue

                # 좌석이 있는 열차 필터링
                available_trains = []
                for train in trains:
                    if train.has_seat() and self._is_target_train(train):
                        available_trains.append(train)

                if available_trains:
                    # 줄바꿈으로 상태 라인 정리
                    print()
                    ColorPrint.print(f"\n좌석을 발견했습니다! ({len(available_trains)}개)", 'green', bold=True)

                    for train in available_trains:
                        train_info = self._format_train_info(train)
                        ColorPrint.print(f"  {train_info}", 'cyan')

                    # 첫 번째 열차 예약 시도
                    target_train = available_trains[0]
                    train_info = self._format_train_info(target_train)
                    ColorPrint.print(f"\n예약 시도: {train_info}", 'yellow')

                    reservation = self.reserve_train(target_train)

                    if reservation:
                        self.reserved = True
                        success_msg = f"\n예약 성공!\n{reservation}"
                        self.notify(success_msg, is_success=True)
                        ColorPrint.print(f"\n결제 기한: {reservation.buy_limit_date} {reservation.buy_limit_time[:2]}:{reservation.buy_limit_time[2:4]}", 'red', bold=True)
                        ColorPrint.print("코레일톡 앱에서 결제를 완료해주세요!", 'red', bold=True)
                        break
                    else:
                        ColorPrint.print("예약 실패 (이미 매진). 계속 모니터링...\n", 'yellow')

            except Exception as e:
                print()  # 상태 라인 정리
                ColorPrint.print(f"\n오류 발생: {e}", 'red')
                # 에러 발생 시 잠시 대기 후 재시도
                time.sleep(interval * 2)
                # 재로그인 시도
                self.login()

            time.sleep(interval)

        # 종료 처리
        if not self.reserved:
            self.notify("모니터링이 종료되었습니다.")

        ColorPrint.print("\n프로그램이 종료되었습니다.", 'cyan')

    def _print_config_info(self):
        """설정 정보 출력"""
        ColorPrint.print("\n" + "=" * 50, 'cyan')
        ColorPrint.print("      코레일 취소표 자동 예약 프로그램", 'cyan', bold=True)
        ColorPrint.print("=" * 50, 'cyan')

        date = self.config['date']
        formatted_date = f"{date[:4]}-{date[4:6]}-{date[6:8]}"

        time_from = self.config.get('time_from', '000000')
        time_to = self.config.get('time_to', '235959')

        print(f"\n  출발역: {self.config['dep']}")
        print(f"  도착역: {self.config['arr']}")
        print(f"  날짜: {formatted_date}")
        print(f"  시간대: {time_from[:2]}:{time_from[2:4]} ~ {time_to[:2]}:{time_to[2:4]}")
        print(f"  열차종류: {self.config.get('train_type', 'ALL')}")
        print(f"  좌석옵션: {self.config.get('reserve_option', 'GENERAL_FIRST')}")

        # 승객 정보
        passengers = self.config.get('passengers', {'adult': 1})
        psg_info = []
        if passengers.get('adult', 0) > 0:
            psg_info.append(f"어른 {passengers['adult']}명")
        if passengers.get('child', 0) > 0:
            psg_info.append(f"어린이 {passengers['child']}명")
        if passengers.get('senior', 0) > 0:
            psg_info.append(f"경로 {passengers['senior']}명")
        print(f"  승객: {', '.join(psg_info) if psg_info else '어른 1명'}")

        # 특정 열차 번호
        if self.config.get('train_numbers'):
            print(f"  열차번호: {', '.join(self.config['train_numbers'])}")

        print()


def main():
    parser = argparse.ArgumentParser(
        description='코레일 취소표 자동 예약 프로그램',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
예시:
  python auto_reservation.py --config config.json
  python auto_reservation.py -c my_config.json
        """
    )
    parser.add_argument(
        '-c', '--config',
        type=str,
        default='config.json',
        help='설정 파일 경로 (기본값: config.json)'
    )

    args = parser.parse_args()

    # 자동 예약 실행
    auto_reserve = KorailAutoReservation(args.config)
    auto_reserve.run()


if __name__ == '__main__':
    main()
