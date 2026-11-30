import 'dart:convert';
import 'dart:io';

import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';

/// 앱 문서 폴더의 JSON 파일 하나에 데이터를 저장한다(Mock 모드용).
class LocalStore {
  LocalStore._(this.dir, this._file, this._data);

  final Directory dir;
  final File _file;
  final Map<String, dynamic> _data;

  static Future<LocalStore> open() async {
    final docs = await getApplicationDocumentsDirectory();
    final dir = Directory(p.join(docs.path, 'privacy_blur'));
    await dir.create(recursive: true);
    final file = File(p.join(dir.path, 'store.json'));
    Map<String, dynamic> data = {};
    if (await file.exists()) {
      try {
        data = Map<String, dynamic>.from(jsonDecode(await file.readAsString()) as Map);
      } catch (_) {
        data = {};
      }
    }
    return LocalStore._(dir, file, data);
  }

  List<Map<String, dynamic>> list(String key) =>
      (_data[key] as List? ?? []).map((e) => Map<String, dynamic>.from(e as Map)).toList();

  Future<void> putList(String key, List<Map<String, dynamic>> value) async {
    _data[key] = value;
    await _file.writeAsString(jsonEncode(_data));
  }

  String? getString(String key) => _data[key] as String?;

  Future<void> putString(String key, String value) async {
    _data[key] = value;
    await _file.writeAsString(jsonEncode(_data));
  }

  /// 하위 폴더 경로(없으면 생성).
  Future<Directory> subDir(String name) async {
    final d = Directory(p.join(dir.path, name));
    await d.create(recursive: true);
    return d;
  }
}
