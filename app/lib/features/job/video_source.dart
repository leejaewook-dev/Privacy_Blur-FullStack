import 'dart:io';

import 'package:dio/dio.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';
import 'package:video_player/video_player.dart';

bool _isUrl(String s) => s.startsWith('http://') || s.startsWith('https://');

/// 로컬 경로/URL 모두 재생.
VideoPlayerController videoControllerFor(String pathOrUrl) => _isUrl(pathOrUrl)
    ? VideoPlayerController.networkUrl(Uri.parse(pathOrUrl))
    : VideoPlayerController.file(File(pathOrUrl));

/// 저장·공유용 로컬 파일 경로(URL이면 내려받는다).
Future<String> ensureLocalFile(String pathOrUrl, String id) async {
  if (!_isUrl(pathOrUrl)) return pathOrUrl;
  final dir = await getTemporaryDirectory();
  // URL에 버전(?v=)이 붙으므로 URL 해시로 이름을 지어 재합성 후 옛 파일을 쓰지 않게 한다.
  final dst = p.join(dir.path, 'privacyblur_${id}_${pathOrUrl.hashCode.abs()}.mp4');
  if (!await File(dst).exists()) await Dio().download(pathOrUrl, dst);
  return dst;
}
