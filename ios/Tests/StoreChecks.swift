// Runs rides through the app's ride log for tests/test_app_store.py, which compares every answer
// with bridge/store.py. Reads a JSON list of rides on standard input and writes a JSON list of
// {"summary", "samples", "again"} or {"error"}. Each ride gets an empty log in a temporary folder.
import Foundation

@main
struct StoreChecks {
    static func main() throws {
        let input = FileHandle.standardInput.readDataToEndOfFile()
        guard let rides = try JSONSerialization.jsonObject(with: input) as? [[String: Any]] else {
            print("Expected a JSON list of rides"); exit(1)
        }
        let base = FileManager.default.temporaryDirectory.appendingPathComponent("viro-store-check-" + UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: base) }
        var answers: [[String: Any]] = []
        for (index, ride) in rides.enumerated() {
            let store = try RideStore(folder: base.appendingPathComponent(String(index)))
            do {
                let summary = try store.save(ride)
                let stored = store.ride(summary["id"] as! String)!
                var note = ride
                note["note"] = "  second   thoughts "
                note["rpe"] = 3
                answers.append([
                    "summary": summary, "samples": stored["samples"]!,
                    "again": try store.save(note),  // A ride already in the log stays as it is.
                    "listed": (store.agenda()["history"] as! [Any]).count,
                    "annotated": try store.annotate(summary["id"], note),
                    "deleted": try store.delete(summary["id"]),
                    "after": (store.agenda()["history"] as! [Any]).count,
                ])
            } catch RideStore.Failure.invalid(let message) {
                answers.append(["error": message])
            } catch RideStore.Failure.malformed {
                answers.append(["error": "Malformed ride"])
            }
        }
        FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: answers))
    }
}
