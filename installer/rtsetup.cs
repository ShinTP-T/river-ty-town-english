// rtsetup.exe: the River-ty Town (English) installer's helper. C# 5, .NET Framework 4.8, built by installer/build_rtsetup.py
// with Windows' own csc.exe. Design: docs/DESIGN.md. Disc readers: FolderSource, ImageSource. The source is only
// ever read.
//
//   rtsetup probe SOURCE [PATCH.json]
//       SOURCE: a disc image (.img .bin .iso .cue .ccd .mds .mdf .nrg), or a drive / folder holding River\ (or River\ itself).
//       One line: "OK <what was found>" (exit 0) or "ERROR <sentence>" (exit 1).
//   rtsetup stage SOURCE PATCH.json PAYLOAD.csv OUTDIR
//       Checks all River\ files against PAYLOAD.csv (size + SHA-256), copies them minus the WinHelp files, applies the
//       patch (riverty-english-patch/1, the arithmetic of tools/patchkit.py), verifies every result, writes RIVER.ini
//       (Status=3), makes USR\ and rips the 4 CD audio tracks to Music\02.wav..05.wav.
//       Output lines: "STEP <text>", "PROGRESS <percent>", "NOTE <sentence>", then "DONE" (exit 0) or "ERROR <sentence>"
//       (exit 1). Nothing is written before every source file has been verified.
using System;
using System.Collections.Generic;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Web.Script.Serialization;

[assembly: System.Reflection.AssemblyTitle("River-ty Town (English) setup helper")]
[assembly: System.Reflection.AssemblyProduct("River-ty Town (English)")]
[assembly: System.Reflection.AssemblyCompany("River-ty Town English Edition")]
[assembly: System.Reflection.AssemblyCopyright("River-ty Town English Edition. Unofficial; not affiliated with Artdink.")]
[assembly: System.Reflection.AssemblyVersion("1.0.0.0")]
[assembly: System.Reflection.AssemblyFileVersion("1.0.0.0")]

namespace RtSetup
{
    public class SetupError : Exception { public SetupError(string m) : base(m) { } }

    // A read-only view of the disc's files, by path relative to the disc root ("River/Data/Zukan.csv"), any case.
    public interface ISource
    {
        bool Exists(string rel);
        long Size(string rel);
        byte[] Read(string rel);
    }

    public class FolderSource : ISource
    {
        readonly string root;
        readonly bool flat;                  // the River folder itself was chosen: "River/x" is "x" here
        public FolderSource(string root)
        {
            this.root = root;
            flat = Resolve("River/River.exe") == null && Resolve("River.exe") != null;
        }

        public static bool OnDisc(string path)
        {
            try { return new DriveInfo(Path.GetPathRoot(Path.GetFullPath(path))).DriveType == DriveType.CDRom; }
            catch (Exception) { return false; }
        }

        string Map(string rel)
        {
            if (!flat) return Resolve(rel);
            return rel.StartsWith("River/", StringComparison.OrdinalIgnoreCase) ? Resolve(rel.Substring(6)) : null;
        }

        string Resolve(string rel)
        {
            string cur = root;
            foreach (string part in rel.Split('/'))
            {
                string hit = null;
                if (Directory.Exists(cur))
                    try
                    {
                        foreach (string e in Directory.EnumerateFileSystemEntries(cur))
                            if (string.Equals(Path.GetFileName(e), part, StringComparison.OrdinalIgnoreCase)) { hit = e; break; }
                    }
                    catch (UnauthorizedAccessException) { throw new SetupError("Windows didn't allow Setup to read " + cur + "."); }
                if (hit == null) return null;
                cur = hit;
            }
            return cur;
        }

        public bool Exists(string rel) { string p = Map(rel); return p != null && File.Exists(p); }
        public long Size(string rel) { string p = Map(rel); return p != null && File.Exists(p) ? new FileInfo(p).Length : -1; }
        public byte[] Read(string rel)
        {
            string p = Map(rel);
            if (p == null || !File.Exists(p)) throw new SetupError("A game file is missing from this " + (OnDisc(root) ? "disc" : "folder") + " (" + rel.Replace('/', '\\') + ").");
            return File.ReadAllBytes(p);
        }
    }

    // ISO 9660 with Joliet names when present. Sectors are 2048 bytes of user data at `DataOffset` in each
    // `SectorSize`-byte sector of the image file, sector 0 at byte `Start`.
    public class ImageSource : ISource
    {
        class Entry { public long Lba; public long Size; }
        readonly FileStream fs;
        public int SectorSize, DataOffset;
        public long Start, VolumeSectors;
        public readonly string DataPath;
        public List<string> CueAudioFiles = new List<string>();   // a .cue with one FILE per track: the audio files, in order
        readonly Dictionary<string, Entry> files = new Dictionary<string, Entry>(StringComparer.OrdinalIgnoreCase);

        const string DAMAGED = "Setup couldn't read the game from this disc image. Make the image again from the disc.";
        const string NOT_IMAGE = "This file isn't a disc image Setup can read. Choose an .img, .bin, .cue, .iso, .ccd, .mds, .mdf or .nrg file, or the game's disc or folder.";

        public static ImageSource Open(string path)
        {
            string ext = Path.GetExtension(path).ToLowerInvariant();
            string data = path;
            List<long> starts = new List<long> { 0 };
            List<string> cueAudio = new List<string>();
            if (ext == ".cue") { data = CueFiles(path, cueAudio); starts.AddRange(CueStarts(path)); }
            else if (ext == ".ccd")
            {
                data = Companion(path, null, new[] { ".img", ".bin" });
                if (data == null) throw new SetupError("The .img file that goes with this .ccd file isn't next to it. Put the two in the same folder.");
            }
            else if (ext == ".mds")
            {
                data = Companion(path, null, new[] { ".mdf" });
                if (data == null) throw new SetupError("The .mdf file that goes with this .mds file isn't next to it. Put the two in the same folder.");
            }
            else if (ext == ".nrg") starts = NrgStarts(path);
            else if (ext != ".iso" && ext != ".img" && ext != ".bin" && ext != ".mdf") throw new SetupError(NOT_IMAGE);
            if (ext == ".bin" || ext == ".img")             // a stored 150-sector pregap before the data
                foreach (int size in new[] { 2048, 2336, 2352, 2448 }) starts.Add(150L * size);
            ImageSource img = new ImageSource(data, starts);
            img.CueAudioFiles = cueAudio;
            return img;
        }

        static List<long> NrgStarts(string nrg)
        {
            List<long> starts = new List<long> { 0 };
            using (FileStream f = File.OpenRead(nrg))
            {
                if (f.Length < 12) throw new SetupError("This .nrg file is too short to be a disc image.");
                byte[] t = new byte[12];
                f.Position = f.Length - 12; f.Read(t, 0, 12);
                long list;
                if (Encoding.ASCII.GetString(t, 0, 4) == "NER5") list = (long)BE(t, 4, 8);
                else if (Encoding.ASCII.GetString(t, 4, 4) == "NERO") list = (long)BE(t, 8, 4);
                else throw new SetupError("This .nrg file has no Nero ending, so it may be incomplete. Make the image again.");
                long pos = list;
                for (int guard = 0; guard < 256 && pos >= 0 && pos + 8 <= f.Length; guard++)
                {
                    byte[] ch = new byte[8];
                    f.Position = pos; f.Read(ch, 0, 8);
                    string id = Encoding.ASCII.GetString(ch, 0, 4);
                    long size = (long)BE(ch, 4, 4);
                    if (id == "END!" || pos + 8 + size > f.Length) break;
                    byte[] d = new byte[Math.Min(size, 1 << 20)];
                    f.Read(d, 0, d.Length);
                    if (id == "DAOX" || id == "DAOI")
                    {
                        int w = id == "DAOX" ? 8 : 4, rec = 18 + 3 * w;
                        for (int o = 22; o + rec <= d.Length; o += rec) { starts.Add((long)BE(d, o + 18 + w, w)); starts.Add((long)BE(d, o + 18, w)); }
                    }
                    else if (id == "ETN2" || id == "ETNF")
                    {
                        int w = id == "ETN2" ? 8 : 4, rec = id == "ETN2" ? 32 : 20;
                        for (int o = 0; o + rec <= d.Length; o += rec) starts.Add((long)BE(d, o, w));
                    }
                    pos += 8 + size;
                }
            }
            return starts;
        }

        static ulong BE(byte[] b, int o, int n) { ulong v = 0; for (int i = 0; i < n; i++) v = v << 8 | b[o + i]; return v; }

        // A descriptor's lines: UTF-8 when valid, else the PC's code page (a Japanese tool may write Shift-JIS names)
        static string[] TextLines(string file)
        {
            byte[] b = File.ReadAllBytes(file);
            string t;
            try { t = new UTF8Encoding(false, true).GetString(b); } catch (DecoderFallbackException) { t = Encoding.Default.GetString(b); }
            if (t.Length > 0 && t[0] == '\uFEFF') t = t.Substring(1);
            return t.Replace("\r\n", "\n").Split('\n');
        }

        // The data file a descriptor names: as written, beside the descriptor, the descriptor's own name with each
        // extension, or the only file of those types in the folder. null: none.
        static string Companion(string descriptor, string named, string[] exts)
        {
            string dir = Path.GetDirectoryName(Path.GetFullPath(descriptor));
            List<string> tries = new List<string>();
            if (!string.IsNullOrEmpty(named))
            {
                if (!named.StartsWith("\\\\") && !named.StartsWith("//")) tries.Add(named);
                tries.Add(Path.GetFileName(named.Replace('/', '\\')));
            }
            foreach (string e in exts) tries.Add(Path.GetFileNameWithoutExtension(descriptor) + e);
            foreach (string t in tries)
            {
                try { string p = Path.IsPathRooted(t) ? t : Path.Combine(dir, t); if (File.Exists(p)) return p; }
                catch (Exception) { }
            }
            try
            {
                List<string> only = new List<string>();
                foreach (string e in exts) only.AddRange(Directory.GetFiles(dir, "*" + e));
                if (only.Count == 1) return only[0];
            }
            catch (Exception) { }
            return null;
        }

        // The .cue's first FILE (the data track); later FILEs that hold AUDIO tracks go to `audio`, in order.
        static string CueFiles(string cue, List<string> audio)
        {
            string data = null, current = null, first = null;
            foreach (string raw in TextLines(cue))
            {
                string line = raw.Trim();
                if (line.StartsWith("FILE ", StringComparison.OrdinalIgnoreCase))
                {
                    int a = line.IndexOf('"'), b = line.LastIndexOf('"');
                    string name = a >= 0 && b > a ? line.Substring(a + 1, b - a - 1) : (line.Split(' ').Length > 1 ? line.Split(' ')[1] : "");
                    if (first == null) first = name;
                    current = Companion(cue, name, data == null ? new[] { ".bin", ".img", ".iso" } : new string[0]);
                    if (data == null) { data = current; if (data == null) break; }
                    else if (current == null) throw new SetupError("A file named in the .cue file (" + name + ") isn't next to it. Put all the image's files in the same folder.");
                }
                else if (line.StartsWith("TRACK ", StringComparison.OrdinalIgnoreCase) && line.ToUpperInvariant().EndsWith("AUDIO")
                         && current != null && current != data && !audio.Contains(current))
                    audio.Add(current);
            }
            if (data == null)
                throw new SetupError(first != null ? "The .bin file named in the .cue file (" + first + ") isn't next to it. Put the two in the same folder."
                                                   : "This .cue file names no data file. Choose the image file itself instead.");
            return data;
        }

        static List<long> CueStarts(string cue)
        {
            List<long> st = new List<long>();
            foreach (string raw in TextLines(cue))
            {
                string l = raw.Trim().ToUpperInvariant();
                if (!l.StartsWith("INDEX 01 ") && !l.StartsWith("INDEX 00 ") && !l.StartsWith("PREGAP ")) continue;
                string[] t = l.Substring(l.LastIndexOf(' ') + 1).Split(':');
                int m, sec, f;
                if (t.Length != 3 || !int.TryParse(t[0], out m) || !int.TryParse(t[1], out sec) || !int.TryParse(t[2], out f)) continue;
                foreach (int size in new[] { 2048, 2336, 2352, 2448 }) st.Add(((m * 60L + sec) * 75 + f) * size);
                break;                                      // only the data track's start matters here
            }
            return st;
        }

        ImageSource(string path, List<long> starts)
        {
            DataPath = path;
            fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read);
            if (!Layout(starts)) throw new SetupError(NOT_IMAGE);
            Scan();
        }

        // The first start, sector size and data offset at which sector 16 holds an ISO 9660 volume descriptor.
        bool Layout(List<long> starts)
        {
            int[][] kinds = { new[] { 2048, 0 }, new[] { 2352, 16 }, new[] { 2352, 24 }, new[] { 2448, 16 }, new[] { 2448, 24 }, new[] { 2336, 8 } };
            List<long> seen = new List<long>();
            foreach (long st in starts)
            {
                if (st < 0 || seen.Contains(st)) continue;
                seen.Add(st);
                foreach (int[] k in kinds)
                {
                    long pos = st + 16L * k[0] + k[1];
                    if (pos + 6 > fs.Length) continue;
                    byte[] v = new byte[6];
                    fs.Position = pos; fs.Read(v, 0, 6);
                    if (v[0] == 1 && v[1] == 'C' && v[2] == 'D' && v[3] == '0' && v[4] == '0' && v[5] == '1')
                    { Start = st; SectorSize = k[0]; DataOffset = k[1]; return true; }
                }
            }
            return false;
        }

        public long FileLength { get { return fs.Length; } }

        byte[] Sector(long lba)
        {
            long pos = Start + lba * SectorSize + DataOffset;
            byte[] b = new byte[2048];
            int got = 0;
            if (pos + 2048 <= fs.Length)
            {
                fs.Position = pos;
                while (got < 2048) { int n = fs.Read(b, got, 2048 - got); if (n <= 0) break; got += n; }
            }
            if (got < 2048) throw new SetupError("The disc image is incomplete: it ends before the game's files do. Make it again from the disc.");
            return b;
        }

        static uint U32(byte[] b, int o) { return (uint)(b[o] | b[o + 1] << 8 | b[o + 2] << 16 | b[o + 3] << 24); }

        void Scan()
        {
            byte[] root = null;
            bool joliet = false;
            for (long lba = 16; lba < 32; lba++)
            {
                byte[] vd = Sector(lba);
                if (vd[1] != 'C' || vd[2] != 'D' || vd[3] != '0' || vd[4] != '0' || vd[5] != '1') throw new SetupError(NOT_IMAGE);
                if (vd[0] == 255) break;
                if (vd[0] == 1 && root == null) { root = new byte[34]; Array.Copy(vd, 156, root, 0, 34); VolumeSectors = U32(vd, 80); }
                if (vd[0] == 2 && vd[88] == 0x25 && vd[89] == 0x2F && (vd[90] == 0x40 || vd[90] == 0x43 || vd[90] == 0x45))
                { root = new byte[34]; Array.Copy(vd, 156, root, 0, 34); joliet = true; }
            }
            if (root == null) throw new SetupError(NOT_IMAGE);
            Walk(U32(root, 2), U32(root, 10), "", joliet, 0);
        }

        readonly HashSet<long> walked = new HashSet<long>();

        void Walk(long lba, long size, string prefix, bool joliet, int depth)
        {
            if (depth > 16 || !walked.Add(lba)) return;
            for (long s = 0; s < (size + 2047) / 2048; s++)
            {
                byte[] d = Sector(lba + s);
                int o = 0;
                while (o < 2048)
                {
                    int len = d[o];
                    if (len == 0) break;
                    if (len < 34 || o + len > 2048 || 33 + d[o + 32] > len) throw new SetupError(DAMAGED);
                    int nameLen = d[o + 32];
                    bool dir = (d[o + 25] & 2) != 0;
                    if (nameLen == 1 && (d[o + 33] == 0 || d[o + 33] == 1)) { o += len; continue; }
                    string name = joliet ? Encoding.BigEndianUnicode.GetString(d, o + 33, nameLen) : Encoding.ASCII.GetString(d, o + 33, nameLen);
                    int semi = name.IndexOf(';');
                    if (semi >= 0) name = name.Substring(0, semi);
                    if (!dir && name.EndsWith(".")) name = name.Substring(0, name.Length - 1);
                    if (dir) Walk(U32(d, o + 2), U32(d, o + 10), prefix + name + "/", joliet, depth + 1);
                    else files[prefix + name] = new Entry { Lba = U32(d, o + 2), Size = U32(d, o + 10) };
                    o += len;
                }
            }
        }

        public bool Exists(string rel) { return files.ContainsKey(rel); }
        public long Size(string rel) { Entry e; return files.TryGetValue(rel, out e) ? e.Size : -1; }

        public byte[] Read(string rel)
        {
            Entry e;
            if (!files.TryGetValue(rel, out e)) throw new SetupError("A game file is missing from the disc image (" + rel.Replace('/', '\\') + "). Make the image again from the disc.");
            if (e.Size > 900L * 1000 * 1000) throw new SetupError(DAMAGED);
            byte[] outb = new byte[e.Size];
            long done = 0;
            for (long s = 0; done < e.Size; s++)
            {
                int n = (int)Math.Min(2048, e.Size - done);
                Array.Copy(Sector(e.Lba + s), 0, outb, done, n);
                done += n;
            }
            return outb;
        }
    }

    // The 4 CD audio tracks: found as runs of sound between silent gaps after the data track.
    public static class Music
    {
        const int RAW = 2352, SILENT = 16, MIN_GAP = 75;
        // Track lengths as measured by this class on the original disc.
        static readonly double[] EXPECTED = { 160.0, 130.8, 158.3, 179.2 };
        const double TOLERANCE = 3.0;
        static readonly byte[] SYNC = { 0, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0 };
        // SHA-256 of the PCM of each WAV ripped from the reference image (a rip with another read offset differs: fine)
        static readonly string[] REFERENCE = {
            "5059c10ac8b09eb2b15c98e83fe0c500c6bd309cb62ba9375b731bc496263801",
            "05e848da73e02648025a37d7704059b320d594d3358112fe9736d638f49b5a41",
            "939981d672f455f304639d7130d1287f099cd9a9f3fbcdffa9c990cb0f8d2b63",
            "dba594097ba79de9dad4574a1d0ecc6c03ac34f0b8f90a869778ee6e24fda0de" };

        public static string NoMusicReason(ImageSource img)
        {
            if (img == null) return "Music is only read from a disc image that includes the CD audio tracks (.img, .bin, .cue, .ccd, .mds, .mdf or .nrg), not from a disc drive, .iso file or folder.";
            if (img.CueAudioFiles.Count > 0) return null;
            if (img.SectorSize != RAW) return "This disc image holds only the data track (no CD audio).";
            if (img.FileLength - img.Start < (img.VolumeSectors + MIN_GAP * 60L) * RAW) return "This disc image holds only the data track (no CD audio).";
            return null;
        }

        static bool Quiet(byte[] b, int o, int n, bool swap)
        {
            for (int i = o; i + 1 < o + n; i += 2)
            {
                int v = swap ? (short)(b[i] << 8 | b[i + 1]) : (short)(b[i] | b[i + 1] << 8);
                if (v > SILENT || v < -SILENT) return false;
            }
            return true;
        }

        // Rough = sum of |sample - previous sample of the same channel|: real music is far smoother in the right byte order.
        static bool Swapped(byte[] b)
        {
            double le = 0, be = 0;
            for (int i = 4; i + 1 < b.Length; i += 2)
            {
                le += Math.Abs((short)(b[i] | b[i + 1] << 8) - (short)(b[i - 4] | b[i - 3] << 8));
                be += Math.Abs((short)(b[i] << 8 | b[i + 1]) - (short)(b[i - 4] << 8 | b[i - 3]));
            }
            return be < le;
        }

        static byte[] ReadAt(FileStream f, long pos, long n)
        {
            byte[] b = new byte[n];
            f.Position = pos;
            int got = 0;
            while (got < n) { int k = f.Read(b, got, (int)(n - got)); if (k <= 0) break; got += k; }
            return b;
        }

        // Tracks as (file, byte start, byte length): a .cue's own audio files, else silence-split after the data track.
        static List<long[]> FindTracks(ImageSource img, List<string> names, out bool swap, Action<int> progress)
        {
            List<long[]> t = new List<long[]>();
            swap = false;
            if (img.CueAudioFiles.Count > 0)
            {
                bool anyWav = false;
                for (int i = 0; i < img.CueAudioFiles.Count; i++)
                {
                    names.Add(img.CueAudioFiles[i]);
                    long off, len; bool wav;
                    AudioRange(img.CueAudioFiles[i], out off, out len, out wav);
                    anyWav |= wav;
                    t.Add(new long[] { i, off, len / 4 * 4 });
                }
                if (!anyWav)
                    using (FileStream f = File.OpenRead(names[0])) swap = Swapped(ReadAt(f, Math.Min(f.Length / 2, 30L * 176400), Math.Min(f.Length / 2, 176400)));
                return t;
            }
            names.Add(img.DataPath);
            using (FileStream f = File.OpenRead(img.DataPath))
            {
                long n = (f.Length - img.Start) / RAW, s = img.VolumeSectors;
                while (s < n && Equal(ReadAt(f, img.Start + s * RAW, 12), SYNC)) s++;   // data track, postgap, ripper leftovers
                long first = s;
                if (n - first < MIN_GAP * 60) return t;
                swap = Swapped(ReadAt(f, img.Start + (first + (n - first) / 3) * RAW, 176400));
                List<bool> quiet = new List<bool>();
                const int CHUNK = 1000;
                for (long c = first; c < n; c += CHUNK)
                {
                    int k = (int)Math.Min(CHUNK, n - c);
                    byte[] b = ReadAt(f, img.Start + c * RAW, (long)k * RAW);
                    for (int i = 0; i < k; i++) quiet.Add(Quiet(b, i * RAW, RAW, swap));
                    progress((int)(50 * (c - first) / (n - first)));
                }
                for (int i = 0; i < MIN_GAP; i++) quiet.Add(true);
                long start = -1, gap = 0;
                for (int i = 0; i < quiet.Count; i++)
                {
                    if (!quiet[i]) { if (start < 0) start = i; gap = 0; }
                    else if (start >= 0 && ++gap >= MIN_GAP)
                    {
                        long end = i - gap + 1;
                        t.Add(new long[] { 0, img.Start + (first + start) * RAW, (end - start) * RAW });
                        start = -1;
                    }
                }
            }
            return t;
        }

        // Where the CD-quality PCM of a .cue's audio file lies: a WAV file's "data" chunk (44.1 kHz, 16-bit, stereo only),
        // or the whole file for raw BINARY tracks. Compressed audio can't be used.
        static void AudioRange(string file, out long off, out long len, out bool wav)
        {
            using (FileStream f = File.OpenRead(file))
            {
                byte[] h = ReadAt(f, 0, Math.Min(f.Length, 12));
                string magic = Encoding.ASCII.GetString(h, 0, Math.Min(4, h.Length));
                wav = false;
                if (magic == "fLaC" || magic == "OggS" || magic.StartsWith("ID3") || (h.Length > 1 && h[0] == 0xFF && (h[1] & 0xE0) == 0xE0))
                    throw new SetupError("the image's audio tracks are compressed (MP3, FLAC or Ogg); Setup needs uncompressed CD audio.");
                if (magic != "RIFF" || h.Length < 12 || Encoding.ASCII.GetString(h, 8, 4) != "WAVE") { off = 0; len = f.Length / RAW * RAW; return; }
                wav = true;
                long pos = 12; bool fmtOk = false;
                while (pos + 8 <= f.Length)
                {
                    byte[] c = ReadAt(f, pos, 8);
                    string id = Encoding.ASCII.GetString(c, 0, 4);
                    long size = U32(c, 4);
                    if (id == "fmt ")
                    {
                        byte[] fm = ReadAt(f, pos + 8, 16);
                        fmtOk = (fm[0] | fm[1] << 8) == 1 && (fm[2] | fm[3] << 8) == 2 && U32(fm, 4) == 44100 && (fm[14] | fm[15] << 8) == 16;
                    }
                    else if (id == "data")
                    {
                        if (!fmtOk) throw new SetupError("the image's audio tracks aren't CD audio (44.1 kHz, 16-bit, stereo).");
                        off = pos + 8; len = Math.Min(size, f.Length - off); return;
                    }
                    pos += 8 + size + (size & 1);
                }
                throw new SetupError("an audio file named in the .cue file is damaged.");
            }
        }

        static uint U32(byte[] b, int o) { return (uint)(b[o] | b[o + 1] << 8 | b[o + 2] << 16 | b[o + 3] << 24); }

        static bool Equal(byte[] a, byte[] b) { if (a.Length != b.Length) return false; for (int i = 0; i < a.Length; i++) if (a[i] != b[i]) return false; return true; }

        // Writes Music\02.wav..05.wav; returns null, or why there is no music.
        public static string Rip(ImageSource img, string outDir, Action<string> say, Action<int> progress)
        {
            string why = NoMusicReason(img);
            if (why != null) return why;
            List<string> names = new List<string>();
            bool swap;
            List<long[]> tracks = FindTracks(img, names, out swap, progress);
            bool ok = tracks.Count == 4;
            for (int i = 0; ok && i < 4; i++) ok = Math.Abs(tracks[i][2] / 176400.0 - EXPECTED[i]) <= TOLERANCE;
            if (!ok) return "The CD audio on this disc image doesn't match the game's 4 music tracks (found " + tracks.Count + ").";
            string dir = Path.Combine(outDir, "Music");
            Directory.CreateDirectory(dir);
            int same = 0;
            for (int i = 0; i < 4; i++)
            {
                byte[] pcm;
                using (FileStream f = File.OpenRead(names[(int)tracks[i][0]])) pcm = ReadAt(f, tracks[i][1], tracks[i][2]);
                if (swap) for (int j = 0; j + 1 < pcm.Length; j += 2) { byte x = pcm[j]; pcm[j] = pcm[j + 1]; pcm[j + 1] = x; }
                int frames = pcm.Length / 4, lo = 0, hi = frames - 1;
                while (lo < frames && Quiet(pcm, lo * 4, 4, false)) lo++;
                while (hi > lo && Quiet(pcm, hi * 4, 4, false)) hi--;
                int len = (hi - lo + 1) * 4;
                using (FileStream w = File.Create(Path.Combine(dir, (i + 2).ToString("00") + ".wav")))
                {
                    BinaryWriter bw = new BinaryWriter(w);
                    bw.Write(Encoding.ASCII.GetBytes("RIFF")); bw.Write(36 + len); bw.Write(Encoding.ASCII.GetBytes("WAVEfmt "));
                    bw.Write(16); bw.Write((short)1); bw.Write((short)2); bw.Write(44100); bw.Write(44100 * 4); bw.Write((short)4); bw.Write((short)16);
                    bw.Write(Encoding.ASCII.GetBytes("data")); bw.Write(len); bw.Write(pcm, lo * 4, len); bw.Flush();
                }
                using (SHA256 h = SHA256.Create()) if (Program.Hex(h.ComputeHash(pcm, lo * 4, len)) == REFERENCE[i]) same++;
                say("STEP Music track " + (i + 1) + " of 4: " + (len / 176400.0).ToString("0.0") + " s");
                progress(50 + 50 * (i + 1) / 4);
            }
            say("NOTE Music: copied from your disc image" + (same == 4 ? " (an exact match of the original)." : "."));
            return null;
        }
    }

    public static class Program
    {
        static readonly string[] NOT_INSTALLED = { "river/river.hlp", "river/river.gid", "river/river.cnt" };
        const string FORMAT = "riverty-english-patch/1";
        const string NOT_RIVERTY = "This isn't the River-ty Town disc (there is no River\\River.exe on it). Choose the game's disc image, its disc drive, or a copy of its files.";

        public static string Hex(byte[] b) { StringBuilder sb = new StringBuilder(64); foreach (byte x in b) sb.Append(x.ToString("x2")); return sb.ToString(); }
        static string Sha(byte[] b) { using (SHA256 h = SHA256.Create()) return Hex(h.ComputeHash(b)); }
        static void Say(string s) { Console.WriteLine(s); Console.Out.Flush(); }

        static int Main(string[] args)
        {
            try
            {
                if (args.Length >= 2 && args.Length <= 4 && args[0] == "probe")
                    return Probe(args[1], args.Length > 2 ? args[2] : null, args.Length > 3 ? args[3] : null);
                if (args.Length == 5 && args[0] == "stage") return Stage(args[1], args[2], args[3], args[4]);
                Say("ERROR usage: rtsetup probe SOURCE [PATCH.json [PAYLOAD.csv]] | rtsetup stage SOURCE PATCH.json PAYLOAD.csv OUTDIR");
                return 2;
            }
            catch (SetupError e) { Say("ERROR " + e.Message); return 1; }
            catch (Exception e)
            {
                if (e is IOException || e is UnauthorizedAccessException || e is ArgumentException || e is NotSupportedException)
                    Say("ERROR Setup couldn't read or write a file: " + e.Message);
                else
                    Say("ERROR Setup ran into an unexpected problem and installed nothing. Please report it on the project's GitHub page, with the Setup log from your Temp folder. (Details: " + e.GetType().Name + ": " + e.Message + ")");
                return 1;
            }
        }

        static ISource Open(string src, out ImageSource img, out string what)
        {
            img = null;
            src = src.Trim().Trim('"');
            if (src.Length == 2 && src[1] == ':') src += "\\";
            if (src.Length == 3 && src.EndsWith(":\\"))
            {
                DriveInfo d = null;
                try { d = new DriveInfo(src); } catch (Exception) { }
                if (d != null && d.DriveType == DriveType.CDRom && !d.IsReady)
                    throw new SetupError("There's no disc in drive " + src.Substring(0, 2) + ". Insert the River-ty Town disc and try again.");
            }
            if (File.Exists(src)) { img = ImageSource.Open(src); what = "disc image"; return img; }
            if (Directory.Exists(src)) { what = FolderSource.OnDisc(src) ? "disc drive" : "folder"; return new FolderSource(src); }
            throw new SetupError("Setup can't find " + src + ".");
        }

        static Dictionary<string, object> LoadPatch(string path)
        {
            JavaScriptSerializer js = new JavaScriptSerializer { MaxJsonLength = int.MaxValue };
            Dictionary<string, object> p = js.DeserializeObject(File.ReadAllText(path, Encoding.UTF8)) as Dictionary<string, object>;
            if (p == null || !p.ContainsKey("format") || (p["format"] as string) != FORMAT) throw new SetupError("The patch file is damaged. Download the installer again.");
            return p;
        }

        static Dictionary<string, object> BuildFor(Dictionary<string, object> patch, byte[] exe)
        {
            Dictionary<string, object> builds = (Dictionary<string, object>)patch["builds"];
            string h = Sha(exe);
            if (!builds.ContainsKey(h))
                throw new SetupError("This disc's River.exe isn't the one this translation was made for (it may be another version of the game, or modified). Nothing was installed.");
            return (Dictionary<string, object>)builds[h];
        }

        static int Probe(string src, string patchPath, string payloadPath)
        {
            ImageSource img; string what;
            ISource s = Open(src, out img, out what);
            if (!s.Exists("River/River.exe")) throw new SetupError(NOT_RIVERTY);
            if (patchPath != null) BuildFor(LoadPatch(patchPath), s.Read("River/River.exe"));
            if (payloadPath != null) CheckFiles(s, what, payloadPath, null, null);
            Say("OK River-ty Town " + what + " recognized; " + (Music.NoMusicReason(img) == null ? "music tracks present." : "no music tracks (the game will run without music)."));
            return 0;
        }

        static byte[] Build(byte[] orig, Dictionary<string, object> f)
        {
            byte[] buf = new byte[Convert.ToInt64(f["size"])];
            foreach (object c in (object[])f["copies"])
            {
                object[] t = (object[])c;
                Array.Copy(orig, Convert.ToInt32(t[1]), buf, Convert.ToInt32(t[0]), Convert.ToInt32(t[2]));
            }
            foreach (object r in (object[])f["runs"])
            {
                object[] t = (object[])r;
                int off = Convert.ToInt32(t[0]);
                string hx = (string)t[1];
                for (int i = 0; i < hx.Length / 2; i++) buf[off + i] = Convert.ToByte(hx.Substring(2 * i, 2), 16);
            }
            return buf;
        }

        static byte[] IniWithStatus3(byte[] ini)
        {
            string t = Encoding.ASCII.GetString(ini);
            List<string> lines = new List<string>(t.Replace("\r\n", "\n").TrimEnd('\n').Split('\n'));
            int win = -1; bool done = false;
            for (int i = 0; i < lines.Count; i++)
            {
                if (lines[i].Trim().Equals("[Window]", StringComparison.OrdinalIgnoreCase)) win = i;
                if (lines[i].StartsWith("Status=", StringComparison.OrdinalIgnoreCase)) { lines[i] = "Status=3"; done = true; }
            }
            if (!done) { if (win < 0) { lines.Add(""); lines.Add("[Window]"); win = lines.Count - 1; } lines.Insert(win + 1, "Status=3"); }
            return Encoding.ASCII.GetBytes(string.Join("\r\n", lines) + "\r\n");
        }

        // Sets an existing "key=" line (first match, any section) to the value; unchanged if the key is absent.
        static byte[] IniSet(byte[] ini, string key, string value)
        {
            string[] lines = Encoding.ASCII.GetString(ini).Replace("\r\n", "\n").TrimEnd('\n').Split('\n');
            for (int i = 0; i < lines.Length; i++)
                if (lines[i].StartsWith(key + "=", StringComparison.OrdinalIgnoreCase)) { lines[i] = key + "=" + value; break; }
            return Encoding.ASCII.GetBytes(string.Join("\r\n", lines) + "\r\n");
        }

        // Checks every file of the River folder against PAYLOAD.csv. The WinHelp files (not installed) are skipped, and
        // RIVER.ini (settings the game rewrites) only has to exist. orig/realName, when given, receive the files read.
        static void CheckFiles(ISource s, string what, string payloadPath, Dictionary<string, byte[]> orig, Dictionary<string, string> realName)
        {
            List<string[]> rows = new List<string[]>();
            foreach (string line in File.ReadAllLines(payloadPath))
            {
                string[] c = line.Split(',');
                if (c.Length == 3 && c[0] != "path") rows.Add(c);
            }
            long total = 0, done = 0;
            foreach (string[] r in rows) total += long.Parse(r[1]);
            string bad = what == "disc image"
                ? "This disc image doesn't match the original River-ty Town disc: {0} {1}. The image may be damaged or modified; make it again from the disc. Nothing was installed."
                : what == "disc drive"
                ? "The disc in the drive doesn't match the original River-ty Town disc: {0} {1}. Clean the disc and try again, or use a disc image. Nothing was installed."
                : "This folder doesn't match the original River-ty Town disc: {0} {1}. Copy the files from the disc again (not from an installed or played copy of the game). Nothing was installed.";
            foreach (string[] r in rows)
            {
                string rel = r[0], shown = rel.Replace('/', '\\');
                bool skip = Array.IndexOf(NOT_INSTALLED, rel.ToLowerInvariant()) >= 0;
                bool loose = rel.Equals("River/RIVER.ini", StringComparison.OrdinalIgnoreCase);
                if (!s.Exists(rel)) { if (skip) continue; throw new SetupError(string.Format(bad, shown, "is missing")); }
                if (skip) continue;
                if (!loose && s.Size(rel) != long.Parse(r[1])) throw new SetupError(string.Format(bad, shown, "has the wrong size"));
                byte[] b = s.Read(rel);
                if (!loose && Sha(b) != r[2]) throw new SetupError(string.Format(bad, shown, "has different contents"));
                if (orig != null) { orig[rel] = b; realName[rel] = rel; }
                done += b.Length;
                if (orig != null) Say("PROGRESS " + (40 * done / Math.Max(1, total)));
            }
        }

        static int Stage(string src, string patchPath, string payloadPath, string outDir)
        {
            Say("STEP Opening the disc");
            ImageSource img; string what;
            ISource s = Open(src, out img, out what);
            if (!s.Exists("River/River.exe")) throw new SetupError(NOT_RIVERTY);
            Dictionary<string, object> build = BuildFor(LoadPatch(patchPath), s.Read("River/River.exe"));

            // 1. every file of the disc's River folder, checked against the payload list (nothing is written yet)
            Dictionary<string, byte[]> orig = new Dictionary<string, byte[]>(StringComparer.OrdinalIgnoreCase);
            Dictionary<string, string> realName = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            Say("STEP Checking the game files on your " + what);
            CheckFiles(s, what, payloadPath, orig, realName);

            // 2. the translated files, built and checked in memory
            Say("STEP Applying the English translation");
            Dictionary<string, byte[]> result = new Dictionary<string, byte[]>(StringComparer.OrdinalIgnoreCase);
            foreach (object o in (object[])build["files"])
            {
                Dictionary<string, object> f = (Dictionary<string, object>)o;
                string rel = "River/" + (string)f["name"];
                if (rel.StartsWith("River/USR/", StringComparison.OrdinalIgnoreCase)) throw new SetupError("The patch file is damaged. Download the installer again.");
                byte[] a = null;
                if (f["orig_sha256"] != null)
                {
                    if (!orig.TryGetValue(rel, out a) || Sha(a) != (string)f["orig_sha256"])
                        throw new SetupError("The patch doesn't fit this disc (" + rel.Replace('/', '\\') + "). Nothing was installed.");
                }
                else realName[rel] = rel;
                byte[] b = Build(a, f);
                if (Sha(b) != (string)f["new_sha256"]) throw new SetupError("Patching " + rel.Replace('/', '\\') + " gave a wrong result. Nothing was installed.");
                result[rel] = b;
            }
            result["River/RIVER.ini"] = IniWithStatus3(orig["River/RIVER.ini"]);

            // 3. write the staged game
            if (Directory.Exists(outDir) && Directory.GetFileSystemEntries(outDir).Length > 0) throw new SetupError("The folder " + outDir + " isn't empty.");
            Say("STEP Writing the game files");
            Dictionary<string, string> expect = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            try
            {
                foreach (string rel in realName.Keys)
                {
                    if (Array.IndexOf(NOT_INSTALLED, rel.ToLowerInvariant()) >= 0) continue;
                    byte[] b;
                    if (!result.TryGetValue(rel, out b)) b = orig[rel];
                    string dst = Path.Combine(outDir, rel.Substring(6).Replace('/', '\\'));
                    Directory.CreateDirectory(Path.GetDirectoryName(dst));
                    File.WriteAllBytes(dst, b);
                    expect[dst] = Sha(b);
                }
                Directory.CreateDirectory(Path.Combine(outDir, "USR"));
                Say("STEP Verifying the installed files");
                foreach (KeyValuePair<string, string> e in expect)
                    if (Sha(File.ReadAllBytes(e.Key)) != e.Value) throw new SetupError("A written file doesn't read back correctly (" + e.Key + "). Check the drive, then try again.");
                Say("PROGRESS 50");
            }
            catch (Exception)
            {
                try { Directory.Delete(outDir, true); } catch (Exception) { }
                throw;
            }

            // 4. music (optional: the game runs without it)
            Say("STEP Reading the music");
            string why;
            try { why = Music.Rip(img, outDir, Say, delegate (int p) { Say("PROGRESS " + (50 + p / 2)); }); }
            catch (SetupError e) { why = "Setup couldn't use the music: " + e.Message; }
            catch (Exception e) { why = "Setup couldn't read the music (" + e.Message + ")."; }
            if (why != null)
            {
                try { if (Directory.Exists(Path.Combine(outDir, "Music"))) Directory.Delete(Path.Combine(outDir, "Music"), true); } catch (Exception) { }
                Say("NOTE No music: " + why + " The game is installed and runs without music. To add music later, run Setup again with an .img/.ccd or .bin/.cue image of your disc. Your saved towns are kept.");
            }
            else
            {
                // The disc's RIVER.ini has Music=0 (off), which suited a CD that had to be in the drive. With the
                // tracks installed, start with music on (Settings > Music still turns it off).
                string ini = Path.Combine(outDir, "RIVER.ini");
                byte[] b = IniSet(File.ReadAllBytes(ini), "Music", "1");
                File.WriteAllBytes(ini, b);
                if (Sha(File.ReadAllBytes(ini)) != Sha(b)) throw new SetupError("A written file doesn't read back correctly (" + ini + "). Check the drive, then try again.");
            }
            Say("PROGRESS 100");
            Say("DONE " + expect.Count + " files");
            return 0;
        }
    }
}
