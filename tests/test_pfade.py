"""Feste Ordner im Container (/data, /models): Pfade zwischen Container und Server übersetzen."""
import json
import pathlib
import subprocess
import types
import unittest
from unittest import mock

from bearmetal_lib import korrektheit as K, pfade
from bearmetal_lib.aufgaben import sandbox

ID = "616bd35d348c47d123062db782614372bb01a9ea2db4c1e697ab4b70c2ddf6f6"
IM_CONTAINER = f"""930 195 0:50 / / rw,relatime - overlay overlay rw
985 930 252:0 /var/lib/docker/containers/{ID}/hostname /etc/hostname rw,relatime - ext4 /dev/sda rw
1071 930 252:0 /home/x/bm /data rw,relatime - ext4 /dev/sda rw
"""
AUF_DEM_SERVER = f"""34 1 252:0 / / rw,relatime shared:1 - ext4 /dev/sda rw
99 34 0:50 / /var/lib/docker/containers/{ID}/mounts/shm rw - tmpfs shm rw
"""
NEU = [("/var/run/docker.sock", "/var/run/docker.sock"), ("/home/x/bm", "/data"), ("/home/x/models", "/models"),
       ("/etc/dokploy/llama", "/etc/dokploy/llama")]
ALT = [("/home/x/bm", "/home/x/bm"), ("/home/x/models", "/home/x/models")]


def mounts(paare):
    return mock.patch.object(pfade, "eigene_mounts", return_value=paare)


class EigeneMounts(unittest.TestCase):
    def setUp(self):
        pfade.eigene_mounts.cache_clear()
        self.addCleanup(pfade.eigene_mounts.cache_clear)

    def test_container_id_aus_mountinfo(self):
        self.assertEqual(pfade.container_id(IM_CONTAINER), ID)
        self.assertIsNone(pfade.container_id(AUF_DEM_SERVER))
        self.assertIsNone(pfade.container_id(""))

    def test_liest_die_einbindungen_von_docker(self):
        antwort = types.SimpleNamespace(stdout=json.dumps([
            {"Type": "bind", "Source": s, "Destination": d} for s, d in NEU]), returncode=0)
        with mock.patch.object(pfade, "_mountinfo", return_value=IM_CONTAINER), \
                mock.patch.object(pfade.subprocess, "run", return_value=antwort) as run:
            self.assertEqual(pfade.eigene_mounts(), NEU)
            pfade.eigene_mounts()
        self.assertEqual(run.call_count, 1)
        self.assertIn(ID, run.call_args[0][0])

    def test_docker_fehler_wird_nicht_gemerkt(self):
        gut = types.SimpleNamespace(stdout="[]", returncode=0)
        with mock.patch.object(pfade, "_mountinfo", return_value=IM_CONTAINER), \
                mock.patch.object(pfade.subprocess, "run", side_effect=[subprocess.CalledProcessError(1, "docker"), gut]):
            with self.assertRaises(subprocess.CalledProcessError):
                pfade.eigene_mounts()
            self.assertEqual(pfade.eigene_mounts(), [])

    def test_ohne_container_bleibt_alles_wie_es_ist(self):
        with mock.patch.object(pfade, "_mountinfo", return_value=AUF_DEM_SERVER), \
                mock.patch.object(pfade.subprocess, "run", side_effect=AssertionError("kein Docker-Aufruf")):
            self.assertIsNone(pfade.eigene_mounts())
            for p in ("/home/x/bm/tmp/a", "/tmp/b", "/data/tmp/c"):
                self.assertEqual((pfade.nach_aussen(p), pfade.nach_innen(p), pfade.fuer_docker(p)), (p, p, p))


class Uebersetzen(unittest.TestCase):
    def test_neue_anordnung(self):
        with mounts(NEU):
            self.assertEqual(pfade.nach_aussen("/data/tmp/w"), "/home/x/bm/tmp/w")
            self.assertEqual(pfade.nach_aussen("/data"), "/home/x/bm")
            self.assertEqual(pfade.nach_innen("/home/x/models/app/models.ini"), "/models/app/models.ini")
            # gleicher Anfang, anderer Ordner
            self.assertEqual(pfade.nach_innen("/home/x/models2/a"), "/home/x/models2/a")
            self.assertEqual(pfade.nach_aussen("/database/a"), "/database/a")

    def test_alte_anordnung_laeuft_unveraendert(self):
        with mounts(ALT):
            for p in ("/home/x/bm/tmp/w", "/home/x/models/hf_cache"):
                self.assertEqual((pfade.nach_aussen(p), pfade.nach_innen(p), pfade.fuer_docker(p)), (p, p, p))

    def test_der_genaueste_ordner_gewinnt(self):
        with mounts([("/a", "/data"), ("/b", "/data/results")]):
            self.assertEqual(pfade.nach_aussen("/data/results/x"), "/b/x")
            self.assertEqual(pfade.nach_innen("/b/x"), "/data/results/x")

    def test_nicht_eingebundener_ordner_wird_gemeldet(self):
        """Docker legte sonst auf dem Server still einen leeren Ordner an."""
        with mounts([("/home/x/models", "/models")]), self.assertRaises(RuntimeError) as e:
            pfade.fuer_docker("/data/tmp/w")
        self.assertIn("/data/tmp/w", str(e.exception))


class Aufrufe(unittest.TestCase):
    def volumes(self, cmd):
        return [cmd[i + 1] for i, x in enumerate(cmd) if x == "-v"]

    def test_sandbox_bekommt_den_pfad_auf_dem_server(self):
        gut = types.SimpleNamespace(returncode=0, stdout='{"passed": 1, "total": 1}', stderr="")
        with mounts(NEU), mock.patch.object(sandbox.subprocess, "run", return_value=gut) as run:
            sandbox.Sandbox("docker").shell("/data/tmp/w", "ls")
            self.assertEqual(self.volumes(run.call_args[0][0]), ["/home/x/bm/tmp/w:/w"])
        with mock.patch.object(sandbox.pfade, "fuer_docker", return_value="/aussen") as f, \
                mock.patch.object(sandbox.subprocess, "run", return_value=gut) as run:
            sandbox.Sandbox("docker").run_tests("x = 1", "f", [])
            self.assertEqual(self.volumes(run.call_args[0][0]), ["/aussen:/w:ro"])
            self.assertEqual(f.call_count, 1)

    def info(self):
        i = K.ContainerInfo.__new__(K.ContainerInfo)
        i.mounts, i.groups, i.env = [("/home/x/models", "/llm")], [], {}
        i.cmd = ["llama-server", "--models-preset", "/llm/app/models.ini"]
        return i

    def test_modelle_von_llama_im_eigenen_ordner(self):
        with mounts(NEU):
            i = self.info()
            self.assertEqual(i.preset_file().as_posix(), "/models/app/models.ini")
            self.assertEqual(i.to_container(pathlib.Path("/models/hf_cache/a.gguf")), "/llm/hf_cache/a.gguf")
        with mounts(ALT):
            i = self.info()
            self.assertEqual(i.preset_file().as_posix(), "/home/x/models/app/models.ini")
            self.assertEqual(i.to_container(pathlib.Path("/home/x/models/a.gguf")), "/llm/a.gguf")

    def test_korrektheit_bindet_ordner_des_servers_ein(self):
        aus = types.SimpleNamespace(returncode=1, stdout="", stderr="x")
        args = types.SimpleNamespace(ctx=512, chunks=1)
        with mounts(NEU), mock.patch.object(K.subprocess, "run", return_value=aus) as run:
            K.run_ppl(args, self.info(), "vulkan", "/llm/a.gguf", {}, "f16", pathlib.PurePosixPath("/data/data/wiki.raw"),
                      mock.Mock(), (pathlib.PurePosixPath("/data/tmp/kld"), "a.kld", "schreiben"))
        self.assertEqual(self.volumes(run.call_args[0][0]),
                         ["/home/x/models:/llm:ro", "/home/x/bm/data:/bearmetal-data:ro", "/home/x/bm/tmp/kld:/kld"])


class Vorlagen(unittest.TestCase):
    ROOT = pathlib.Path(__file__).resolve().parent.parent

    def test_compose_hat_feste_ordner_und_behaelt_die_namen(self):
        c = (self.ROOT / "deploy/compose.yml").read_text(encoding="utf-8")
        for zeile in ("BEARMETAL_DATA: /data", "- ${BEARMETAL_DATA}:/data", "- ${MODELS_DIR}:/models",
                      "- ${LLAMA_COMPOSE_DIR}:${LLAMA_COMPOSE_DIR}:ro"):
            self.assertIn(zeile, c)
        self.assertIn("BEARMETAL_DATA=/data", (self.ROOT / "Dockerfile").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
