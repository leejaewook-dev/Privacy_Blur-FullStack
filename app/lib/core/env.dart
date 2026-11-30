/// 실행 환경 설정.
///
/// 백엔드 연결 전에는 기본값(USE_MOCK=true)으로 기기 안에서만 동작한다.
/// 서버 연결 시:
///   flutter run --dart-define=USE_MOCK=false --dart-define=BASE_URL=http://<서버>:8000/api
class Env {
  static const bool useMock = bool.fromEnvironment('USE_MOCK', defaultValue: true);
  static const String baseUrl =
      String.fromEnvironment('BASE_URL', defaultValue: 'http://10.0.2.2:8000/api');
}
