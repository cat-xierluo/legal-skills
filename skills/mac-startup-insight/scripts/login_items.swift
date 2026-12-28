// Legacy session list is partial. Never resolve the URLs or open login items.
import CoreServices
import Foundation

guard let list = LSSharedFileListCreate(nil, kLSSharedFileListSessionLoginItems.takeUnretainedValue(), nil)?.takeRetainedValue(),
      let items = LSSharedFileListCopySnapshot(list, nil)?.takeRetainedValue() as? [LSSharedFileListItem]
else { exit(1) }
let names = items.map { LSSharedFileListItemCopyDisplayName($0).takeRetainedValue() as String }
FileHandle.standardOutput.write(try JSONEncoder().encode(names))
