"""Optional independent export check. Requires fitdecode.

    python tests/verify_fit.py ride.fit [ride.tcx] [--sdk] [--schemas DIR]

--sdk also runs garmin-fit-sdk. --schemas uses lxml and local copies of
TrainingCenterDatabasev2.xsd and ActivityExtensionv2.xsd from Garmin.
"""

import argparse
from datetime import datetime
from math import isclose
from pathlib import Path
import xml.etree.ElementTree as ET

import fitdecode


TCX = '{http://www.garmin.com/xmlschemas/TrainingCenterDatabase/v2}'
EXT = '{http://www.garmin.com/xmlschemas/ActivityExtension/v2}'


def validate_schemas(tcx, directory):
    from lxml import etree

    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    doc = etree.parse(str(tcx), parser)
    core = etree.XMLSchema(file=str(directory / 'TrainingCenterDatabasev2.xsd'))
    ext = etree.XMLSchema(file=str(directory / 'ActivityExtensionv2.xsd'))
    core.assertValid(doc)
    for extension in doc.iter(EXT + 'TPX', EXT + 'LX'):
        ext.assertValid(extension)


def compare_point(record, point):
    stamp = datetime.fromisoformat(point.findtext(TCX + 'Time').replace('Z', '+00:00'))
    assert record['timestamp'] == stamp.replace(microsecond=0)
    position = point.find(TCX + 'Position')
    if position is None:
        assert 'position_lat' not in record and 'position_long' not in record
    else:
        for field, name in [('position_lat', 'LatitudeDegrees'), ('position_long', 'LongitudeDegrees')]:
            degrees = record[field] * 180 / 2**31  # fitdecode leaves semicircles as raw integers
            assert isclose(degrees, float(position.findtext(TCX + name)), abs_tol=1e-6), field
    for field, path in [('heart_rate', TCX + 'HeartRateBpm/' + TCX + 'Value'),
                        ('cadence', TCX + 'Cadence'), ('power', './/' + EXT + 'Watts')]:
        text = point.findtext(path)
        assert record.get(field) == (None if text is None else int(text)), field
    for field, path, tolerance in [('distance', TCX + 'DistanceMeters', 0.0051),
                                   ('altitude', TCX + 'AltitudeMeters', 0.1001),
                                   ('speed', './/' + EXT + 'Speed', 0.0011)]:
        text = point.findtext(path)
        if text is None:
            assert record.get(field) is None, field
        else:
            assert isclose(record[field], float(text), abs_tol=tolerance), field


def verify(fit, tcx):
    if tcx:
        activity = ET.parse(tcx).find('.//' + TCX + 'Activity')
        assert activity.get('Sport') == 'Biking'
        lap = activity.find(TCX + 'Lap')
        points = iter(lap.iter(TCX + 'Trackpoint'))
    summaries = {}
    running = False
    records = starts = 0
    last = None
    with fitdecode.FitReader(str(fit), check_crc=fitdecode.CrcCheck.RAISE,
                             error_handling=fitdecode.ErrorHandling.RAISE) as reader:
        for msg in reader:
            if not isinstance(msg, fitdecode.FitDataMessage):
                continue
            row = {field.name: field.value for field in msg.fields}
            if 'timestamp' in row:
                assert last is None or row['timestamp'] >= last
                last = row['timestamp']
            if msg.name == 'event':
                assert row['event'] == 'timer'
                assert row['event_type'] == ('stop_all' if running else 'start')
                running = not running
                starts += int(running)
            elif msg.name == 'record':
                assert running
                if 'position_lat' in row:
                    assert -2**31 < row['position_lat'] < 2**31 and -2**31 < row['position_long'] < 2**31
                if tcx:
                    compare_point(row, next(points))
                records += 1
            else:
                assert msg.name not in summaries
                summaries[msg.name] = row
    assert records and not running
    assert summaries['file_id']['type'] == 'activity'
    assert summaries['activity']['num_sessions'] == summaries['session']['num_laps'] == 1
    session = summaries['session']
    assert session['sport'] == 'cycling' and session['sub_sport'] == 'virtual_activity'
    assert summaries['lap']['sub_sport'] == 'virtual_activity' and summaries['sport']['sub_sport'] == 'virtual_activity'
    for field in ('timestamp', 'start_time', 'total_distance', 'total_timer_time', 'total_elapsed_time',
                  'total_ascent', 'avg_power', 'max_power', 'avg_heart_rate', 'avg_cadence'):
        assert session[field] == summaries['lap'][field], field
    assert session['total_timer_time'] == summaries['activity']['total_timer_time']
    if tcx:
        assert next(points, None) is None and len(lap.findall(TCX + 'Track')) == starts
        assert float(lap.findtext(TCX + 'TotalTimeSeconds')) == session['total_timer_time']
        assert isclose(float(lap.findtext(TCX + 'DistanceMeters')), session['total_distance'], abs_tol=0.0051)
    print(f"Verified {records} records, {starts} timer intervals, {session['total_timer_time']} active seconds")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fit', type=Path)
    parser.add_argument('tcx', type=Path, nargs='?')
    parser.add_argument('--sdk', action='store_true')
    parser.add_argument('--schemas', type=Path)
    args = parser.parse_args()
    if args.schemas:
        if not args.tcx:
            parser.error('--schemas requires a TCX file')
        validate_schemas(args.tcx, args.schemas)
    if args.sdk:
        from garmin_fit_sdk import Decoder, Stream

        decoder = Decoder(Stream.from_file(str(args.fit)))
        assert decoder.is_fit() and decoder.check_integrity()
        # check_integrity() consumes the stream in some SDK releases.
        messages, errors = Decoder(Stream.from_file(str(args.fit))).read()
        assert not errors, errors
        assert messages['session_mesgs'][0]['sub_sport'] == 'virtual_activity'
    verify(args.fit, args.tcx)
