// Pointer-table scan for the stage path strings and DTI property-function
// decompiles for map-editor format research. Read-only; bounded JSON output.
// MIT, Thingolus.
// @category DDDA
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.data.StringDataInstance;
import ghidra.program.model.listing.Data;
import ghidra.program.model.listing.DataIterator;
import ghidra.program.model.listing.Function;
import ghidra.program.model.mem.MemoryBlock;
import ghidra.program.model.symbol.Reference;
import ghidra.program.model.symbol.ReferenceIterator;
import ghidra.program.model.address.Address;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

public class StageResearch2 extends GhidraScript {
    private String quote(String value) {
        StringBuilder out = new StringBuilder("\"");
        for (char c : value.toCharArray()) {
            if (c == '"' || c == '\\') out.append('\\').append(c);
            else if (c < 32) out.append(String.format("\\u%04x", (int) c));
            else out.append(c);
        }
        return out.append('"').toString();
    }

    public void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length != 2) throw new IllegalArgumentException("expected-hash and output path required");
        String hash = currentProgram.getExecutableSHA256();
        if (hash == null || !hash.equalsIgnoreCase(args[0])) throw new IllegalStateException("hash mismatch");
        long lo = 0x1472e5fL, hi = 0x14e6c54L;

        // Part A: scan initialized memory for 4-byte pointers into the string region.
        List<String> pointerRuns = new ArrayList<>();
        for (MemoryBlock block : currentProgram.getMemory().getBlocks()) {
            if (!block.isInitialized() || block.isExecute()) continue;
            long start = block.getStart().getOffset();
            int size = (int) Math.min(block.getSize(), 64L * 1024 * 1024);
            byte[] bytes = new byte[size];
            block.getBytes(block.getStart(), bytes);
            int runStart = -1, runCount = 0;
            for (int at = 0; at + 4 <= size; at += 4) {
                long value = ((bytes[at] & 0xFFL)) | ((bytes[at + 1] & 0xFFL) << 8)
                    | ((bytes[at + 2] & 0xFFL) << 16) | ((bytes[at + 3] & 0xFFL) << 24);
                boolean hit = value >= lo && value <= hi;
                if (hit && runStart < 0) { runStart = at; runCount = 0; }
                if (hit) runCount++;
                if (!hit && runStart >= 0) {
                    if (runCount >= 4 && pointerRuns.size() < 64) {
                        Address runAddress = block.getStart().add(runStart);
                        List<String> xr = new ArrayList<>();
                        ReferenceIterator incoming =
                            currentProgram.getReferenceManager().getReferencesTo(runAddress);
                        while (incoming.hasNext() && xr.size() < 6) {
                            Reference ref = incoming.next();
                            Function owner = getFunctionContaining(ref.getFromAddress());
                            xr.add("{\"from\":" + quote(ref.getFromAddress().toString())
                                + ",\"function\":" + (owner == null ? "null" : quote(owner.getName())) + "}");
                        }
                        pointerRuns.add("{\"block\":" + quote(block.getName())
                            + ",\"address\":" + quote(runAddress.toString())
                            + ",\"pointers\":" + runCount
                            + ",\"stride\":4,\"xrefs\":[" + String.join(",", xr) + "]}");
                    }
                    runStart = -1;
                }
            }
        }

        // Part A2: also look for structured records (pointer every 8/12/16 bytes).
        // Covered implicitly: runs with stride 4 catch dense tables; sparse strides are
        // detected by counting all pointers into the region per block.
        List<String> blockCounts = new ArrayList<>();
        for (MemoryBlock block : currentProgram.getMemory().getBlocks()) {
            if (!block.isInitialized() || block.isExecute()) continue;
            int size = (int) Math.min(block.getSize(), 64L * 1024 * 1024);
            byte[] bytes = new byte[size];
            block.getBytes(block.getStart(), bytes);
            int count = 0;
            long first = -1, last = -1;
            for (int at = 0; at + 4 <= size; at += 4) {
                long value = ((bytes[at] & 0xFFL)) | ((bytes[at + 1] & 0xFFL) << 8)
                    | ((bytes[at + 2] & 0xFFL) << 16) | ((bytes[at + 3] & 0xFFL) << 24);
                if (value >= lo && value <= hi) {
                    count++;
                    if (first < 0) first = block.getStart().getOffset() + at;
                    last = block.getStart().getOffset() + at;
                }
            }
            if (count > 0)
                blockCounts.add("{\"block\":" + quote(block.getName()) + ",\"pointers\":" + count
                    + ",\"first\":" + quote(Long.toHexString(first))
                    + ",\"last\":" + quote(Long.toHexString(last)) + "}");
        }

        // Part B: decompile functions that reference known property-name strings.
        String[] propertyNames = {"nodeData", "nodeInfo", "mSbcFilter", "mSbcType",
            "mUnitKindList", "mLayoutIDArray", "mAreaHitShapeList", "mLifeAreaArray",
            "mKillAreaList", "mIsDisableSplit", "mDLCNo", "mStartPos"};
        Map<String, Address> found = new LinkedHashMap<>();
        DataIterator it = currentProgram.getListing().getDefinedData(true);
        while (it.hasNext() && !monitor.isCancelled()) {
            Data data = it.next();
            String value = StringDataInstance.getStringDataInstance(data).getStringValue();
            if (value == null) continue;
            for (String want : propertyNames)
                if (value.equals(want) && !found.containsKey(want)) found.put(want, data.getAddress());
        }
        Set<Long> decompiled = new LinkedHashSet<>();
        List<String> functions = new ArrayList<>();
        DecompInterface decomp = new DecompInterface();
        try {
            if (!decomp.openProgram(currentProgram)) throw new IllegalStateException("decompiler failed");
            for (Map.Entry<String, Address> entry : found.entrySet()) {
                ReferenceIterator incoming =
                    currentProgram.getReferenceManager().getReferencesTo(entry.getValue());
                while (incoming.hasNext() && functions.size() < 14) {
                    Function owner = getFunctionContaining(incoming.next().getFromAddress());
                    if (owner == null || decompiled.contains(owner.getEntryPoint().getOffset())) continue;
                    decompiled.add(owner.getEntryPoint().getOffset());
                    DecompileResults result = decomp.decompileFunction(owner, 45, monitor);
                    String code = result.decompileCompleted() ? result.getDecompiledFunction().getC() : null;
                    if (code != null && code.length() > 60000) code = code.substring(0, 60000);
                    functions.add("{\"seed\":" + quote(entry.getKey())
                        + ",\"function\":" + quote(owner.getName())
                        + ",\"entry\":" + quote(owner.getEntryPoint().toString())
                        + ",\"code\":" + (code == null ? "null" : quote(code)) + "}");
                }
            }
        } finally { decomp.dispose(); }

        String json = "{\"success\":true"
            + ",\"pointer_runs\":[" + String.join(",", pointerRuns) + "]"
            + ",\"block_pointer_counts\":[" + String.join(",", blockCounts) + "]"
            + ",\"property_functions\":[" + String.join(",", functions) + "]}";
        Files.writeString(Path.of(args[1]), json, StandardCharsets.UTF_8);
        println("StageResearch2 complete: " + pointerRuns.size() + " runs, " + functions.size() + " functions");
    }
}
