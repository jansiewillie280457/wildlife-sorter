#!/usr/bin/env python3
"""
Wildlife Sorter - sorts wildlife photos into species folders and adds species keywords.

It uses BioCLIP 2, a free AI model trained on hundreds of thousands of species,
and only lets it choose from the animals in species.csv (edit that file to add more).
Everything runs on this Mac; no photos are uploaded anywhere.

Your original photos are never moved or changed (unless you choose --tag-originals,
which only adds keywords to them). Sorted COPIES go into the output folder:

    Output/Mammals/Leopard/...
    Output/Birds/Lilac-breasted Roller/...
    Output/_Check me/<best guess>/...     (the AI was not sure)
    Output/_No animal/...                 (landscapes, cars, people, ...)

You can stop at any time (Ctrl+C or close the window) and run again: it carries on
where it stopped, using the log file _sorting_log.csv in the output folder.
"""
import argparse
import csv
import hashlib
import io
import json
import os
import queue
import re
import shutil
import subprocess
import traceback
import sys
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


# ----------------------------------------------------------------------------- taxonomy
# BioCLIP was trained on full taxonomic names, so giving it the whole tree
# (class, order, family) keeps groups apart: owls vs eagles, mongooses vs genets.
def _m(names, phylum, cls, order, family):
    return {n: (phylum, cls, order, family) for n in names.split()}

TAXONOMY = {}
C = "Chordata"
for args in [
    # ---- mammals
    ("Panthera Acinonyx Caracal Leptailurus Felis", C, "Mammalia", "Carnivora", "Felidae"),
    ("Crocuta Parahyaena Proteles", C, "Mammalia", "Carnivora", "Hyaenidae"),
    ("Lycaon Canis Otocyon Vulpes", C, "Mammalia", "Carnivora", "Canidae"),
    ("Mellivora Ictonyx Aonyx Hydrictis", C, "Mammalia", "Carnivora", "Mustelidae"),
    ("Civettictis Genetta", C, "Mammalia", "Carnivora", "Viverridae"),
    ("Suricata Mungos Helogale Herpestes Cynictis Atilax Ichneumia", C, "Mammalia", "Carnivora", "Herpestidae"),
    ("Arctocephalus", C, "Mammalia", "Carnivora", "Otariidae"),
    ("Loxodonta", C, "Mammalia", "Proboscidea", "Elephantidae"),
    ("Ceratotherium Diceros", C, "Mammalia", "Perissodactyla", "Rhinocerotidae"),
    ("Equus", C, "Mammalia", "Perissodactyla", "Equidae"),
    ("Hippopotamus", C, "Mammalia", "Artiodactyla", "Hippopotamidae"),
    ("Giraffa", C, "Mammalia", "Artiodactyla", "Giraffidae"),
    ("Phacochoerus Potamochoerus", C, "Mammalia", "Artiodactyla", "Suidae"),
    ("Syncerus Aepyceros Tragelaphus Taurotragus Hippotragus Oryx Connochaetes Alcelaphus "
     "Damaliscus Antidorcas Kobus Redunca Pelea Oreotragus Raphicerus Sylvicapra Cephalophus "
     "Philantomba Neotragus Ourebia", C, "Mammalia", "Artiodactyla", "Bovidae"),
    ("Eubalaena", C, "Mammalia", "Artiodactyla", "Balaenidae"),
    ("Megaptera", C, "Mammalia", "Artiodactyla", "Balaenopteridae"),
    ("Tursiops", C, "Mammalia", "Artiodactyla", "Delphinidae"),
    ("Papio Chlorocebus Cercopithecus", C, "Mammalia", "Primates", "Cercopithecidae"),
    ("Otolemur Galago", C, "Mammalia", "Primates", "Galagidae"),
    ("Procavia", C, "Mammalia", "Hyracoidea", "Procaviidae"),
    ("Orycteropus", C, "Mammalia", "Tubulidentata", "Orycteropodidae"),
    ("Smutsia", C, "Mammalia", "Pholidota", "Manidae"),
    ("Hystrix", C, "Mammalia", "Rodentia", "Hystricidae"),
    ("Pedetes", C, "Mammalia", "Rodentia", "Pedetidae"),
    ("Paraxerus Xerus", C, "Mammalia", "Rodentia", "Sciuridae"),
    ("Rhabdomys", C, "Mammalia", "Rodentia", "Muridae"),
    ("Lepus", C, "Mammalia", "Lagomorpha", "Leporidae"),
    # ---- birds: non-passerines
    ("Struthio", C, "Aves", "Struthioniformes", "Struthionidae"),
    ("Ardeotis Neotis Afrotis Lophotis Lissotis", C, "Aves", "Otidiformes", "Otididae"),
    ("Sagittarius", C, "Aves", "Accipitriformes", "Sagittariidae"),
    ("Polemaetus Aquila Hieraaetus Stephanoaetus Terathopius Circaetus Haliaeetus Lophaetus "
     "Clanga Elanus Milvus Buteo Kaupifalco Polyboroides Micronisus Melierax Accipiter Circus "
     "Gyps Torgos Trigonoceps Necrosyrtes Gypaetus", C, "Aves", "Accipitriformes", "Accipitridae"),
    ("Pandion", C, "Aves", "Accipitriformes", "Pandionidae"),
    ("Falco Polihierax", C, "Aves", "Falconiformes", "Falconidae"),
    ("Bubo Scotopelia Ptilopsis Otus Glaucidium Asio Strix", C, "Aves", "Strigiformes", "Strigidae"),
    ("Tyto", C, "Aves", "Strigiformes", "Tytonidae"),
    ("Caprimulgus", C, "Aves", "Caprimulgiformes", "Caprimulgidae"),
    ("Apus Cypsiurus", C, "Aves", "Apodiformes", "Apodidae"),
    ("Bucorvus", C, "Aves", "Bucerotiformes", "Bucorvidae"),
    ("Tockus Lophoceros Bycanistes", C, "Aves", "Bucerotiformes", "Bucerotidae"),
    ("Upupa", C, "Aves", "Bucerotiformes", "Upupidae"),
    ("Phoeniculus Rhinopomastus", C, "Aves", "Bucerotiformes", "Phoeniculidae"),
    ("Coracias Eurystomus", C, "Aves", "Coraciiformes", "Coraciidae"),
    ("Halcyon Ispidina Corythornis Ceryle Megaceryle", C, "Aves", "Coraciiformes", "Alcedinidae"),
    ("Merops", C, "Aves", "Coraciiformes", "Meropidae"),
    ("Corythaixoides Gallirex Tauraco", C, "Aves", "Musophagiformes", "Musophagidae"),
    ("Centropus Chrysococcyx Clamator", C, "Aves", "Cuculiformes", "Cuculidae"),
    ("Colius Urocolius", C, "Aves", "Coliiformes", "Coliidae"),
    ("Lybius Tricholaema Trachyphonus", C, "Aves", "Piciformes", "Lybiidae"),
    ("Campethera Chloropicus Dendropicos", C, "Aves", "Piciformes", "Picidae"),
    ("Indicator", C, "Aves", "Piciformes", "Indicatoridae"),
    ("Columba Treron Streptopelia Spilopelia Oena Turtur", C, "Aves", "Columbiformes", "Columbidae"),
    ("Pterocles", C, "Aves", "Pterocliformes", "Pteroclidae"),
    ("Poicephalus", C, "Aves", "Psittaciformes", "Psittacidae"),
    ("Agapornis", C, "Aves", "Psittaciformes", "Psittaculidae"),
    ("Numida Guttera", C, "Aves", "Galliformes", "Numididae"),
    ("Pternistis Ortygornis Campocolinus", C, "Aves", "Galliformes", "Phasianidae"),
    ("Alopochen Plectropterus Sarkidiornis Dendrocygna Anas Tadorna Spatula", C, "Aves", "Anseriformes", "Anatidae"),
    ("Tachybaptus", C, "Aves", "Podicipediformes", "Podicipedidae"),
    ("Microcarbo Phalacrocorax", C, "Aves", "Suliformes", "Phalacrocoracidae"),
    ("Anhinga", C, "Aves", "Suliformes", "Anhingidae"),
    ("Morus", C, "Aves", "Suliformes", "Sulidae"),
    ("Pelecanus", C, "Aves", "Pelecaniformes", "Pelecanidae"),
    ("Ardea Egretta Bubulcus Ardeola Butorides Nycticorax", C, "Aves", "Pelecaniformes", "Ardeidae"),
    ("Scopus", C, "Aves", "Pelecaniformes", "Scopidae"),
    ("Threskiornis Bostrychia Plegadis Geronticus Platalea", C, "Aves", "Pelecaniformes", "Threskiornithidae"),
    ("Mycteria Ephippiorhynchus Leptoptilos Ciconia Anastomus", C, "Aves", "Ciconiiformes", "Ciconiidae"),
    ("Phoenicopterus Phoeniconaias", C, "Aves", "Phoenicopteriformes", "Phoenicopteridae"),
    ("Balearica Grus", C, "Aves", "Gruiformes", "Gruidae"),
    ("Fulica Gallinula Porphyrio Zapornia", C, "Aves", "Gruiformes", "Rallidae"),
    ("Actophilornis", C, "Aves", "Charadriiformes", "Jacanidae"),
    ("Vanellus Charadrius", C, "Aves", "Charadriiformes", "Charadriidae"),
    ("Burhinus", C, "Aves", "Charadriiformes", "Burhinidae"),
    ("Himantopus Recurvirostra", C, "Aves", "Charadriiformes", "Recurvirostridae"),
    ("Actitis Tringa Calidris", C, "Aves", "Charadriiformes", "Scolopacidae"),
    ("Rhinoptilus Cursorius", C, "Aves", "Charadriiformes", "Glareolidae"),
    ("Chroicocephalus Larus Hydroprogne Thalasseus Chlidonias", C, "Aves", "Charadriiformes", "Laridae"),
    ("Spheniscus", C, "Aves", "Sphenisciformes", "Spheniscidae"),
    # ---- birds: passerines
    ("Dicrurus", C, "Aves", "Passeriformes", "Dicruridae"),
    ("Urolestes Lanius Eurocephalus", C, "Aves", "Passeriformes", "Laniidae"),
    ("Prionops", C, "Aves", "Passeriformes", "Vangidae"),
    ("Nilaus Dryoscopus Laniarius Telophorus Chlorophoneus Malaconotus Tchagra", C, "Aves", "Passeriformes", "Malaconotidae"),
    ("Batis", C, "Aves", "Passeriformes", "Platysteiridae"),
    ("Terpsiphone", C, "Aves", "Passeriformes", "Monarchidae"),
    ("Melaenornis Muscicapa Cossypha Cercotrichas Oenanthe Myrmecocichla Saxicola Thamnolaea", C, "Aves", "Passeriformes", "Muscicapidae"),
    ("Oriolus", C, "Aves", "Passeriformes", "Oriolidae"),
    ("Corvus", C, "Aves", "Passeriformes", "Corvidae"),
    ("Lamprotornis Cinnyricinclus Creatophora Onychognathus Acridotheres", C, "Aves", "Passeriformes", "Sturnidae"),
    ("Buphagus", C, "Aves", "Passeriformes", "Buphagidae"),
    ("Turdoides", C, "Aves", "Passeriformes", "Leiothrichidae"),
    ("Pycnonotus Andropadus", C, "Aves", "Passeriformes", "Pycnonotidae"),
    ("Turdus", C, "Aves", "Passeriformes", "Turdidae"),
    ("Cisticola Prinia Apalis Camaroptera", C, "Aves", "Passeriformes", "Cisticolidae"),
    ("Sylvietta", C, "Aves", "Passeriformes", "Macrosphenidae"),
    ("Zosterops", C, "Aves", "Passeriformes", "Zosteropidae"),
    ("Melaniparus", C, "Aves", "Passeriformes", "Paridae"),
    ("Anthoscopus", C, "Aves", "Passeriformes", "Remizidae"),
    ("Hirundo Cecropis Ptyonoprogne", C, "Aves", "Passeriformes", "Hirundinidae"),
    ("Mirafra Calendulauda Chersomanes Eremopterix", C, "Aves", "Passeriformes", "Alaudidae"),
    ("Motacilla Macronyx Anthus", C, "Aves", "Passeriformes", "Motacillidae"),
    ("Cinnyris Chalcomitra Hedydipna Nectarinia Anthobaphes", C, "Aves", "Passeriformes", "Nectariniidae"),
    ("Promerops", C, "Aves", "Passeriformes", "Promeropidae"),
    ("Passer Gymnoris", C, "Aves", "Passeriformes", "Passeridae"),
    ("Plocepasser Philetairus Bubalornis Ploceus Amblyospiza Sporopipes Quelea Euplectes", C, "Aves", "Passeriformes", "Ploceidae"),
    ("Vidua", C, "Aves", "Passeriformes", "Viduidae"),
    ("Uraeginthus Granatina Estrilda Pytilia Lagonosticta Spermestes Amadina", C, "Aves", "Passeriformes", "Estrildidae"),
    ("Crithagra Serinus", C, "Aves", "Passeriformes", "Fringillidae"),
    ("Emberiza", C, "Aves", "Passeriformes", "Emberizidae"),
    # ---- reptiles & frogs
    ("Crocodylus", C, "Reptilia", "Crocodylia", "Crocodylidae"),
    ("Varanus", C, "Reptilia", "Squamata", "Varanidae"),
    ("Chamaeleo", C, "Reptilia", "Squamata", "Chamaeleonidae"),
    ("Acanthocercus Agama", C, "Reptilia", "Squamata", "Agamidae"),
    ("Trachylepis", C, "Reptilia", "Squamata", "Scincidae"),
    ("Python", C, "Reptilia", "Squamata", "Pythonidae"),
    ("Dendroaspis Naja", C, "Reptilia", "Squamata", "Elapidae"),
    ("Bitis", C, "Reptilia", "Squamata", "Viperidae"),
    ("Dispholidus Thelotornis", C, "Reptilia", "Squamata", "Colubridae"),
    ("Stigmochelys", C, "Reptilia", "Testudines", "Testudinidae"),
    ("Pelomedusa Pelusios", C, "Reptilia", "Testudines", "Pelomedusidae"),
    ("Chiromantis", C, "Amphibia", "Anura", "Rhacophoridae"),
    ("Sclerophrys", C, "Amphibia", "Anura", "Bufonidae"),
    # ---- insects and spiders (added 9 Dec: without their family tree the AI hardly saw them,
    # and a bee on a flower became a 'Springhare')
    ("Apis Xylocopa", "Arthropoda", "Insecta", "Hymenoptera", "Apidae"),
    ("Trichonephila", "Arthropoda", "Arachnida", "Araneae", "Araneidae"),
]:
    TAXONOMY.update(_m(*args))

# Names that are a whole group rather than a species: their full lineage.
GROUPS = {
    "Chiroptera": "Animalia Chordata Mammalia Chiroptera",
    "Lepidoptera": "Animalia Arthropoda Insecta Lepidoptera",
    "Scarabaeinae": "Animalia Arthropoda Insecta Coleoptera Scarabaeidae Scarabaeinae",
    "Odonata": "Animalia Arthropoda Insecta Odonata",
    "Araneae": "Animalia Arthropoda Arachnida Araneae",
    "Vespidae": "Animalia Arthropoda Insecta Hymenoptera Vespidae",
    "Heterocera": "Animalia Arthropoda Insecta Lepidoptera",
    "Caelifera": "Animalia Arthropoda Insecta Orthoptera Caelifera",
    "Mantodea": "Animalia Arthropoda Insecta Mantodea",
    "Coleoptera": "Animalia Arthropoda Insecta Coleoptera",
    "Formicidae": "Animalia Arthropoda Insecta Hymenoptera Formicidae",
    "Diptera": "Animalia Arthropoda Insecta Diptera",
    "Isoptera": "Animalia Arthropoda Insecta Blattodea Termitoidae",
    "Scorpiones": "Animalia Arthropoda Arachnida Scorpiones",
    "Diplopoda": "Animalia Arthropoda Diplopoda",
}


def lineage(scientific):
    """'Circaetus cinereus' -> 'Animalia Chordata Aves Accipitriformes Accipitridae Circaetus cinereus'"""
    scientific = (scientific or "").strip()
    if not scientific:
        return ""
    if scientific in GROUPS:
        return GROUPS[scientific]
    genus = scientific.split()[0]
    t = TAXONOMY.get(genus)
    if not t:
        return ""
    return " ".join(("Animalia",) + t + (scientific,))


HERE = Path(__file__).resolve().parent
# Work offline when every AI model is already downloaded (fast start, no internet needed,
# nothing that can time out). Only go online to fetch a model that is still missing.
_HF_CACHE = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub"
_NEEDED = ["models--imageomics--bioclip-2"]
if all((_HF_CACHE / m / "snapshots").is_dir() for m in _NEEDED):
    os.environ["HF_HUB_OFFLINE"] = "1"
else:
    os.environ.pop("HF_HUB_OFFLINE", None)
    os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "120")   # slow connections: don't give up after 10 s
    os.environ.setdefault("HF_HUB_ETAG_TIMEOUT", "30")
os.environ.setdefault("HF_HUB_DISABLE_IMPLICIT_TOKEN", "1")
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")

PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".heic", ".heif"}
RAW_EXTS = {".cr2", ".cr3", ".nef", ".arw", ".orf", ".raf", ".rw2", ".dng", ".pef", ".srw"}
# Formats exiftool can write keywords into directly; RAW files get a .xmp sidecar instead
# (Lightroom and Bridge read .xmp sidecars).
EMBED_KEYWORD_EXTS = {".jpg", ".jpeg", ".tif", ".tiff", ".png", ".heic", ".heif", ".dng"}

NO_ANIMAL_PROMPTS = {
    "Landscape": "a photo of a landscape with no animals",
    "Sky or sunset": "a photo of the sky or a sunset",
    "Vehicle": "a photo of a car or safari vehicle",
    "People": "a photo of people",
    "Trees and plants": "a photo of trees and plants",
    "Flowers": "a photo of flowers",
    "Buildings or camp": "a photo of a building, tent or campsite",
    "Road": "a photo of a dirt road",
    "Water": "a photo of a river or waterhole with no animals",
    "Bridge": "a photo of a bridge",
    "Rocks": "a photo of rocks with no animals",
    "Boat or ship": "a photo of a boat, ship or cruise liner",
    "Sea or beach": "a photo of the sea, waves or a beach with no animals",
    "Harbour or city": "a photo of a harbour, city or town",
    "Aeroplane": "a photo of an aeroplane or helicopter",
    # farm animals and pets: not wildlife (a cow is not a buffalo)
    "Cattle": "a photo of domestic cattle, cows or oxen on a farm",
    "Sheep or goats": "a photo of domestic sheep or goats",
    "Horses or donkeys": "a photo of horses or donkeys",
    "Dogs": "a photo of a domestic dog",
    "Cats": "a photo of a domestic cat",
    "Chickens": "a photo of chickens or other poultry",
}

MODELS = {
    "bioclip-2": "hf-hub:imageomics/bioclip-2",   # most accurate (ViT-L/14)
    "bioclip": "hf-hub:imageomics/bioclip",       # about 3x faster, a bit less accurate
}

LOG_NAME = "_sorting_log.csv"
LOG_FIELDS = ["source", "copy", "group", "species", "scientific_name", "confidence",
              "status", "second_guess", "second_confidence", "third_guess", "third_confidence"]


# ----------------------------------------------------------------------------- labels
class Label:
    def __init__(self, group, common, scientific, regions="", afrikaans=""):
        self.group, self.common, self.scientific = group, common, scientific
        self.regions = regions.lower().split()
        self.afrikaans = (afrikaans or "").strip()

    @property
    def folder(self):
        """Folder name in the library: 'Leopard - Luiperd' (just 'Hamerkop' when both names are the same)."""
        if self.is_animal and self.afrikaans and self.afrikaans.lower() != self.common.lower():
            return safe_name(f"{self.common} - {self.afrikaans}")
        return safe_name(self.common)

    @property
    def is_animal(self):
        return self.group != "_No animal"

    def keywords(self):
        if not self.is_animal:
            return []
        kws = [self.common.upper()]
        if self.afrikaans and self.afrikaans.lower() != self.common.lower():
            kws.append(self.afrikaans.upper())
        group_kw = {"Mammals": "MAMMAL", "Birds": "BIRD", "Reptiles": "REPTILE",
                    "Frogs": "FROG", "Insects and Spiders": "INSECT"}.get(self.group, self.group.upper())
        kws.append(group_kw)
        if " " in self.scientific:  # only real binomial names, not "Chiroptera"
            kws.append(self.scientific)
        return kws


MY_SPECIES = HERE / "my_species.csv"
SPECIES_FIELDS = ["group", "common_name", "afrikaans_name", "scientific_name", "regions"]
GROUP_NAMES = ["Mammals", "Birds", "Reptiles", "Frogs", "Insects and Spiders"]


def add_my_species(group, common, afrikaans, scientific):
    new = not MY_SPECIES.exists()
    with open(MY_SPECIES, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=SPECIES_FIELDS)
        if new:
            w.writeheader()
        w.writerow({"group": group, "common_name": common, "afrikaans_name": afrikaans,
                    "scientific_name": scientific, "regions": ""})


REGIONS = {"kruger": "Kruger Park", "kgalagadi": "Kgalagadi", "all": "All of southern Africa"}


def load_labels(species_csv, region="all"):
    """Read species.csv. With a region, only animals found there are used
    (a species with an empty 'regions' column is always used)."""
    labels = []
    files = [Path(species_csv)]
    if MY_SPECIES.exists():                 # animals added in the library window
        files.append(MY_SPECIES)
    seen = set()
    for path in files:
      with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            common = (row.get("common_name") or "").strip()
            if not common or common.startswith("#") or common.lower() in seen:
                continue
            seen.add(common.lower())
            lab = Label((row.get("group") or "Other").strip(), common,
                        (row.get("scientific_name") or "").strip(), row.get("regions") or "",
                        row.get("afrikaans_name") or "")
            if region != "all" and lab.regions and region not in lab.regions:
                continue
            labels.append(lab)
    if not labels:
        sys.exit(f"No species found in {species_csv}")
    for name in NO_ANIMAL_PROMPTS:
        labels.append(Label("_No animal", name, ""))
    return labels


def prompts_for(label):
    if not label.is_animal:
        return [NO_ANIMAL_PROMPTS[label.common]]
    p = [f"a photo of {label.common}."]
    full = lineage(label.scientific)
    if full:
        # BioCLIP's own training formats: taxonomic, and taxonomic + common name
        p.append(f"a photo of {full}.")
        p.append(f"a photo of {full} with common name {label.common}.")
    elif label.scientific:
        p.append(f"a photo of {label.scientific}.")
        p.append(f"a photo of {label.scientific} with common name {label.common}.")
    return p


def safe_name(s):
    return "".join(c for c in s if c not in '/\\:*?"<>|').strip() or "Unknown"


# ----------------------------------------------------------------------------- model
class Classifier:
    def __init__(self, model_key, labels, cache_dir):
        import torch
        import open_clip
        self.torch = torch
        if torch.backends.mps.is_available():
            self.device = "mps"        # Apple Silicon graphics chip
        elif torch.cuda.is_available():
            self.device = "cuda"
        else:
            self.device = "cpu"
        name = MODELS[model_key]
        print(f"Loading AI model {model_key} on {self.device} (first time downloads ~1-2 GB)...")
        self.model, _, self.preprocess = open_clip.create_model_and_transforms(name)
        self.model = self.model.to(self.device).eval()
        self.labels = labels
        self.text_features = self._text_features(open_clip.get_tokenizer(name), model_key, cache_dir)

    def _text_features(self, tokenizer, model_key, cache_dir):
        torch = self.torch
        key = hashlib.sha1(("v4|" + model_key + "|" + "|".join(
            f"{l.group}/{l.common}/{l.scientific}" for l in self.labels)).encode()).hexdigest()[:16]
        cache = Path(cache_dir) / f"text_{key}.pt"
        if cache.exists():
            return torch.load(cache, map_location=self.device)
        print(f"Preparing {len(self.labels)} species names (only needed once)...")
        feats = []
        with torch.no_grad():
            for lab in self.labels:
                tokens = tokenizer(prompts_for(lab)).to(self.device)
                f = self.model.encode_text(tokens)
                f = f / f.norm(dim=-1, keepdim=True)
                f = f.mean(dim=0)
                feats.append(f / f.norm())
        feats = torch.stack(feats)
        cache.parent.mkdir(parents=True, exist_ok=True)
        torch.save(feats.cpu(), cache)
        return feats

    def classify(self, images):
        """images: list of PIL images -> list of [(label_index, probability), ...] top 3"""
        torch = self.torch
        # Look twice: the whole photo, and zoomed in on the middle (where the
        # photographer usually puts the animal). Small birds get far more detail.
        views = []
        for im in images:
            w, h = im.size
            cw, ch = int(w * 0.55), int(h * 0.55)
            left, top = (w - cw) // 2, (h - ch) // 2
            views.append(self.preprocess(im))
            views.append(self.preprocess(im.crop((left, top, left + cw, top + ch))))
        batch = torch.stack(views).to(self.device)
        with torch.no_grad():
            f = self.model.encode_image(batch)
            f = f / f.norm(dim=-1, keepdim=True)
            logits = 100.0 * f @ self.text_features.T
            p = logits.softmax(dim=-1).cpu().view(len(images), 2, -1)
            # use whichever view the AI is more certain about, blended with the other
            sure = p.max(dim=-1).values                      # [n, 2]
            wts = torch.softmax(sure * 4, dim=1).unsqueeze(-1)
            probs = (p * wts).sum(dim=1)
        out = []
        for p in probs:
            vals, idx = p.topk(3)
            out.append([(int(i), float(v)) for i, v in zip(idx, vals)])
        return out

    def _best_view(self, p, weights):
        """Several animals in one photo (a gemsbok AND a springbok): do NOT mix them - that gives
        an animal in between (an aardvark). Take the close-up the AI is surest about (a little
        help for the detector's more certain boxes). -> index of that view"""
        animal = self.torch.tensor([l.is_animal for l in self.labels])
        sure = p.masked_fill(~animal, 0).max(dim=-1).values
        score = [float(sure[k]) * (0.6 + 0.4 * min(1.0, float(weights[k]))) for k in range(len(weights))]
        return max(range(len(score)), key=score.__getitem__)

    def probs_all(self, views, whole_last=False):
        """views: [(image, weight)] of ONE photo -> probabilities over ALL labels (animals and
        'no animal' things like Bridge or Landscape), weighted over the views."""
        torch = self.torch
        with torch.no_grad():
            f = self.model.encode_image(torch.stack([self.preprocess(im) for im, _ in views]).to(self.device))
            f = f / f.norm(dim=-1, keepdim=True)
            p = (100.0 * f @ self.text_features.T).softmax(dim=-1).cpu()
        wts = [float(wt) for _, wt in views]
        close = list(range(len(views) - 1)) if whole_last else list(range(len(views)))
        if len(views) > 1 and len(close) >= 1:
            # close-ups: the one the AI is surest about; the whole photo counts a little
            whole = [k for k in range(len(views)) if k not in close]
            b = close[self._best_view(p[close], [wts[k] for k in close])]
            if whole:
                return 0.75 * p[b] + 0.25 * p[whole].mean(0)
            return p[b]
        w = torch.tensor(wts).unsqueeze(-1)
        return (p * w).sum(0) / w.sum()

    def embed_views(self, views):
        """views: [(image, weight)] of ONE photo -> (picture fingerprint as a numpy vector,
        probabilities over all labels). The fingerprint is what 'my photos' compares."""
        torch = self.torch
        with torch.no_grad():
            f = self.model.encode_image(torch.stack([self.preprocess(im) for im, _ in views]).to(self.device))
            f = f / f.norm(dim=-1, keepdim=True)
            p = (100.0 * f @ self.text_features.T).softmax(dim=-1).cpu()
        b = self._best_view(p, [float(wt) for _, wt in views])     # one animal, not a mix
        emb = f[b].cpu().float()
        emb = emb / emb.norm()
        return emb.numpy(), p[b]

    def classify_groups(self, groups, embeddings=None, nothing=None, also=None):
        """groups: per photo a list of (close-up image, weight). Only animal species are
        considered (MegaDetector already decided there is an animal).
        -> per photo [(label_index, probability), ...] top 3"""
        torch = self.torch
        flat, owner, wts = [], [], []
        for gi, g in enumerate(groups):
            for im, w in g:
                flat.append(self.preprocess(im))
                owner.append(gi)
                wts.append(w)
        if not flat:
            if also is not None:
                also.extend([[] for _ in groups])
            if nothing is not None:
                nothing.extend([(0.0, "")] * len(groups))
            if embeddings is not None:
                embeddings.extend([None] * len(groups))
            return [[] for _ in groups]
        animal_mask = torch.tensor([l.is_animal for l in self.labels], device=self.device)
        with torch.no_grad():
            f = self.model.encode_image(torch.stack(flat).to(self.device))
            f = f / f.norm(dim=-1, keepdim=True)
            logits = 100.0 * f @ self.text_features.T
            p_all = logits.softmax(dim=-1).cpu()
            logits = logits.masked_fill(~animal_mask, float("-inf"))
            p = logits.softmax(dim=-1).cpu()
            not_animal = (~animal_mask).cpu()
        out = []
        for gi in range(len(groups)):
            idx = [k for k, o in enumerate(owner) if o == gi]
            if not idx:
                out.append([])
                if embeddings is not None:
                    embeddings.append(None)
                if nothing is not None:
                    nothing.append((0.0, ""))
                if also is not None:
                    also.append([])
                continue
            b = idx[self._best_view(p[idx], [wts[k] for k in idx])]   # each animal on its own
            prob = p[b]
            if nothing is not None:
                na = p_all[b].masked_fill(~not_animal, 0)
                nothing.append((float(na.sum()), self.labels[int(na.argmax())].common))
            vals, top = prob.topk(5)
            out.append([(int(i), float(v)) for i, v in zip(top, vals)])
            if also is not None:            # other animals in the photo the AI is sure about
                best_i = int(top[0])
                extra = []
                for k in idx:
                    if k == b:
                        continue
                    v, i = p[k].max(dim=-1)
                    if float(v) >= 0.60 and int(i) != best_i and int(i) not in extra:
                        extra.append(int(i))
                also.append(extra)
            if embeddings is not None:
                e = f[b].cpu().float()
                embeddings.append((e / e.norm()).numpy())
        return out


# ----------------------------------------------------------------------------- detector
class AnimalDetector:
    """MegaDetector (made for wildlife photos): finds animals, people and vehicles and
    draws a box around each. The species AI then only looks at a close-up of the animal."""
    URL = "https://github.com/agentmorris/MegaDetector/releases/download/v5.0/md_v5a.0.0.pt"
    NAMES = {"1": "animal", "2": "person", "3": "vehicle"}

    def __init__(self, cache_dir, device):
        try:
            import megadetector  # noqa: F401
        except ImportError:
            print("Installing MegaDetector (one time, a few minutes)...")
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", "megadetector"], check=True)
        weights = Path(cache_dir) / "md_v5a.0.0.pt"
        if not weights.exists() or weights.stat().st_size < 200_000_000:
            print("Downloading MegaDetector model (one time, 280 MB)...")
            import urllib.request
            weights.parent.mkdir(parents=True, exist_ok=True)
            part = weights.with_suffix(".part")
            urllib.request.urlretrieve(self.URL, part)
            os.replace(part, weights)
        from megadetector.detection.run_detector import load_detector
        try:
            self.det = load_detector(str(weights), detector_options={"device": device})
        except TypeError:
            self.det = load_detector(str(weights))

    def detect(self, image):
        """-> list of (kind, confidence, (x, y, w, h) as fractions of the photo)"""
        r = self.det.generate_detections_one_image(image, "photo", detection_threshold=0.1)
        return [(self.NAMES.get(str(d["category"]), "other"), float(d["conf"]), tuple(d["bbox"]))
                for d in (r.get("detections") or [])]


def sure_enough(top, labels, threshold=0.50, group_mass=None):
    """May the AI put this photo straight into the animal folder? top: [(label_index, prob), ...]
    best first. Yes when it is at least 50% sure, or when its first answer is clearly ahead of the
    second (at least 35% and twice as likely). For a general name (Spider, Butterfly...) it is
    enough that the whole group (e.g. insects and spiders) is very likely and the name leads."""
    if not top:
        return False
    best_i, best_p = top[0]
    second = top[1][1] if len(top) > 1 else 0.0
    if best_p >= threshold:
        return True
    if best_p >= 0.35 and best_p >= 2 * second:
        return True
    lab = labels[best_i]
    if group_mass and " " not in lab.scientific and group_mass.get(lab.group, 0) >= 0.70 \
            and best_p >= 1.5 * second:
        return True
    return False


def decide(detections):
    """-> ('animal', boxes) / ('People', []) / ('Vehicles', []) / ('No animal found', [])"""
    animals = sorted([d for d in detections if d[0] == "animal" and d[1] >= 0.2], key=lambda d: -d[1])
    a = animals[0][1] if animals else 0.0
    p = max([d[1] for d in detections if d[0] == "person"] or [0.0])
    v = max([d[1] for d in detections if d[0] == "vehicle"] or [0.0])
    if p >= 0.3 and p >= a:
        return "People", []
    if v >= 0.4 and v >= a:
        return "Vehicles", []          # a Land Rover is not an aardvark
    if animals:
        return "animal", animals[:3]
    if v >= 0.4:
        return "Vehicles", []
    return "No animal found", []


def close_up(image, box, pad=0.25):
    """Square close-up around a detection box, with some room around the animal."""
    W, H = image.size
    x, y, w, h = box
    cx, cy = (x + w / 2) * W, (y + h / 2) * H
    side = max(w * W, h * H) * (1 + 2 * pad)
    side = max(side, 64)
    l, t = max(0, cx - side / 2), max(0, cy - side / 2)
    r, b = min(W, cx + side / 2), min(H, cy + side / 2)
    return image.crop((int(l), int(t), int(r), int(b)))


# ----------------------------------------------------------------------------- images
def load_image(path):
    from PIL import Image, ImageOps
    ext = path.suffix.lower()
    if ext in RAW_EXTS:
        import rawpy
        with rawpy.imread(str(path)) as raw:
            thumb = raw.extract_thumb()
        if thumb.format == rawpy.ThumbFormat.JPEG:
            img = Image.open(io.BytesIO(thumb.data))
        else:
            img = Image.fromarray(thumb.data)
    else:
        img = Image.open(path)
    img.draft("RGB", (1280, 1280))  # decode big JPEGs at reduced size: much faster
    img = ImageOps.exif_transpose(img)
    img = img.convert("RGB")
    img.thumbnail((1280, 1280))
    return img


def find_photos(sources, exclude):
    exclude = exclude.resolve()
    for src in sources:
        for root, dirs, files in os.walk(src):
            rootp = Path(root).resolve()
            if rootp == exclude or exclude in rootp.parents:
                dirs[:] = []
                continue
            dirs[:] = sorted(d for d in dirs if not d.startswith(".")
                             and " - Sorted" not in d          # our own output folders
                             and not d.endswith((".photoslibrary", ".lrlibrary", ".lrdata")))
            for fn in sorted(files):
                if fn.startswith("."):
                    continue
                p = Path(root) / fn
                if p.suffix.lower() in PHOTO_EXTS | RAW_EXTS:
                    yield p


# ----------------------------------------------------------------------------- keywords
def find_exiftool():
    local = HERE / "exiftool" / "exiftool"
    if local.exists():
        return ["perl", str(local)]
    found = shutil.which("exiftool")
    return [found] if found else None


class ExifTool:
    """Keeps one exiftool running and feeds it files (fast for tens of thousands of files)."""

    def __init__(self, cmd):
        self.cmd = cmd
        self.lock = threading.Lock()      # one question at a time: two at once made it hang for ever
        self._start()

    def _start(self):
        self.p = subprocess.Popen(self.cmd + ["-stay_open", "True", "-@", "-"],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, text=True, encoding="utf-8")

    def run(self, args, timeout=60):
        with self.lock:
            p = self.p
            stuck = threading.Event()

            def give_up():                     # no answer in time: stop it (the readline then ends)
                stuck.set()
                try:
                    p.kill()
                except Exception:
                    pass
            timer = threading.Timer(timeout, give_up)
            timer.daemon = True
            try:
                p.stdin.write("\n".join(args) + "\n-execute\n")
                p.stdin.flush()
                timer.start()
                out = []
                while True:
                    line = p.stdout.readline()
                    if not line or line.strip() == "{ready}":
                        break
                    out.append(line)
                timer.cancel()
                if stuck.is_set() or not line:
                    raise TimeoutError("exiftool did not answer")
                return "".join(out)
            except Exception:
                timer.cancel()
                try:                           # stuck: start a fresh exiftool, carry on without it
                    self.p.kill()
                except Exception:
                    pass
                self._start()
                raise

    def add_keywords(self, path, keywords):
        if not keywords:
            return
        kw_args = []
        for k in keywords:
            # "-=" then "+=" adds the keyword without making duplicates
            kw_args += [f"-XMP-dc:Subject-={k}", f"-XMP-dc:Subject+={k}"]
        ext = path.suffix.lower()
        if ext in EMBED_KEYWORD_EXTS:
            if ext in {".jpg", ".jpeg", ".tif", ".tiff"}:
                for k in keywords:
                    kw_args += [f"-IPTC:Keywords-={k}", f"-IPTC:Keywords+={k}"]
                kw_args += ["-IPTC:CodedCharacterSet=UTF8"]
            self.run(["-overwrite_original", "-P"] + kw_args + [str(path)])
        else:  # RAW: write a Lightroom-style sidecar  IMG_1234.xmp
            sidecar = path.with_suffix(".xmp")
            if sidecar.exists():
                self.run(["-overwrite_original"] + kw_args + [str(sidecar)])
            else:
                self.run(["-o", str(sidecar)] + kw_args + [str(path)])

    def close(self):
        try:
            self.p.stdin.write("-stay_open\nFalse\n")
            self.p.stdin.flush()
            self.p.wait(timeout=10)
        except Exception:
            self.p.kill()


# ----------------------------------------------------------------------------- region
def ask_region(folder_names):
    """No longer asked (8 Dec 2026): game farms all over South Africa have Gemsbok, Sable, Roan...
    so the AI always considers every animal in species.csv."""
    return "all"


def _ask_region_old(folder_names):
    """Ask on the Mac which area the photos are from. Returns a key of REGIONS, or None if cancelled."""
    where = ", ".join(folder_names)[:120]
    # "with timeout": otherwise macOS gives up on an unanswered window after 2 minutes
    script = ('with timeout of 86400 seconds\n'
              'activate\n'
              'return button returned of (display dialog "Where were the photos in  \\"' + where.replace('"', "'") +
              '\\"  taken?\\n\\nThe AI then only considers animals and birds that occur there."'
              ' buttons {"All of southern Africa", "Kgalagadi", "Kruger Park"} default button "Kruger Park"'
              ' with title "Wildlife Sorter - Region")\n'
              'end timeout')
    try:
        r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=86400)
    except Exception:
        return "all"            # not on a Mac: use everything
    if r.returncode != 0:
        if "-128" in r.stderr:      # cancelled
            return None
        print(f"Region window failed ({r.stderr.strip()}) - using all of southern Africa.")
        return "all"
    ans = r.stdout.strip()
    return {"Kruger Park": "kruger", "Kgalagadi": "kgalagadi"}.get(ans, "all")


# ----------------------------------------------------------------------------- sorting
def unique_destination(folder, src, tag=None):
    """Never overwrite: cameras reuse file names (IMG_0001 comes round again)."""
    dest = folder / src.name
    if not dest.exists():
        return dest
    parent_tag = safe_name(tag or src.parent.name)
    dest = folder / f"{src.stem} ({parent_tag}){src.suffix}"
    n = 2
    while dest.exists():
        dest = folder / f"{src.stem} ({parent_tag} {n}){src.suffix}"
        n += 1
    return dest


def read_log(log_path):
    done = set()
    if log_path.exists():
        with open(log_path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                done.add(row["source"])
    return done


def _top_folder(src):
    """/Volumes/PHOTOGRAFIE/2016 KGALAGADI-KRUGER/WILLIE/x.jpg -> /Volumes/PHOTOGRAFIE/2016 KGALAGADI-KRUGER
    (on the Mac's own disc: the folder the photo is in)."""
    parts = src.split("/")
    if len(parts) > 4 and parts[1] == "Volumes":
        return "/".join(parts[:4])
    if len(parts) > 5:
        return "/".join(parts[:5])
    return str(Path(src).parent) if src else ""


def plain(s):
    """lower case, no accents: 'Spookvoël' -> 'spookvoel'"""
    s = unicodedata.normalize("NFKD", str(s).lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def nfc(s):
    """macOS can spell 'ë' in two ways; compare names in one spelling."""
    return unicodedata.normalize("NFC", str(s))


CORRECTIONS_NAME = "_corrections.csv"
KEYWORD_FIXES = "_keyword_fixes.csv"
CATEGORIES_FILE = "_my_categories.txt"     # Willie's own groups for photos without wildlife
DEFAULT_CATEGORIES = ["People", "Grandchildren", "Namakwa Flowers", "Landscape", "Property"]
CORRECTION_FIELDS = ["old_copy", "new_copy", "group", "species", "scientific_name", "status"]


def add_correction(lib, old_copy, new_copy, label, status):
    """The library window never rewrites the log (a sort may be busy writing it); it notes
    each move here, and tidy_library folds the notes into the log before the next sort."""
    path = Path(lib) / CORRECTIONS_NAME
    new = not path.exists()
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CORRECTION_FIELDS)
        if new:
            w.writeheader()
        w.writerow({"old_copy": str(old_copy), "new_copy": str(new_copy or ""),
                    "group": label.group if label else "_No animal",
                    "species": label.common if label else "No animal found",
                    "scientific_name": label.scientific if label else "", "status": status})


def tidy_library(lib, species_csv=None):
    """Run before sorting (never while sorting):
    1. folds the library window's corrections into _sorting_log.csv
    2. renames English-only species folders to 'English - Afrikaans' (once; also after a merge)."""
    lib = Path(lib)
    if not lib.is_dir():
        return
    labels = load_labels(species_csv or HERE / "species.csv")
    rename = {nfc(safe_name(l.common)): l.folder for l in labels
              if l.is_animal and l.folder != safe_name(l.common)}
    by_sci = {plain(l.scientific): l for l in labels if l.is_animal and " " in l.scientific}

    def new_name(name):
        if nfc(name) in rename:
            return rename[nfc(name)]
        p = plain(name)
        for sci, l in by_sci.items():           # a folder made by hand with the scientific name in it
            if sci in p and nfc(name) != nfc(l.folder):
                return l.folder
        return None
    dir_map, file_map = {}, {}
    for g in sorted(lib.iterdir()):
        if not g.is_dir() or g.name.startswith(".") or (g.name.startswith("_") and g.name != "_Check me"):
            continue
        for d in sorted(g.iterdir()):
            new = new_name(d.name) if d.is_dir() else None
            if not new:
                continue
            target = g / new
            if not target.exists():
                os.rename(d, target)
                dir_map[nfc(d)] = str(target)
                print(f"Renamed folder: {d.name}  ->  {new}")
                continue
            # both exist: move the photos across, then remove the empty English folder
            for f in sorted(d.iterdir()):
                if f.name == ".DS_Store":
                    continue
                if f.is_file():
                    t = _merge_target(target, f, "2")
                    shutil.move(str(f), str(t))
                    file_map[nfc(f)] = str(t)
            try:
                for x in d.iterdir():
                    if x.name == ".DS_Store":
                        os.remove(x)
                d.rmdir()
            except OSError:
                pass

    corr = {}
    cpath = lib / CORRECTIONS_NAME
    applying = lib / (CORRECTIONS_NAME + ".applying")
    if cpath.exists() and not applying.exists():
        os.replace(cpath, applying)
    if applying.exists():
        with open(applying, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                corr[nfc(r["old_copy"])] = r
    log = lib / LOG_NAME
    if (dir_map or file_map or corr) and log.exists():
        with open(log, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        for r in rows:
            c = r.get("copy") or ""
            if not c:
                continue
            for _ in range(20):                       # a photo can have been moved more than once
                k = nfc(c)
                if k in corr:
                    x = corr[k]
                    c = x["new_copy"]
                    for fld in ("group", "species", "scientific_name", "status"):
                        r[fld] = x[fld]
                    if not c:
                        break
                    continue
                if k in file_map:
                    c = file_map[k]
                elif nfc(Path(c).parent) in dir_map:
                    c = str(Path(dir_map[nfc(Path(c).parent)]) / Path(c).name)
                break
            r["copy"] = c
        tmp = log.with_suffix(".csv.tmp")
        with open(tmp, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=LOG_FIELDS)
            w.writeheader()
            for r in rows:
                w.writerow({k: r.get(k, "") for k in LOG_FIELDS})
        os.replace(tmp, log)
    if applying.exists():
        os.remove(applying)


_MODELS = {}      # AI models kept loaded between the folders of a queue


def main(argv=None):
    ap = argparse.ArgumentParser(description="Sort wildlife photos into species folders.")
    ap.add_argument("sources", nargs="*", help="Folder(s) with photos")
    ap.add_argument("output", nargs="?", help="Folder for the sorted copies")
    ap.add_argument("--threshold", type=float, default=0.50,
                    help="How sure the AI must be (0-1) before a photo goes straight into a "
                         "species folder. Lower = fewer 'Check me' photos but more mistakes.")
    ap.add_argument("--model", choices=MODELS, default="bioclip-2")
    ap.add_argument("--move", action="store_true",
                    help="MOVE photos instead of copying (saves disk space).")
    ap.add_argument("--no-copy", action="store_true",
                    help="Do not copy at all: only write keywords and the log.")
    ap.add_argument("--tag-originals", action="store_true",
                    help="Also add species keywords to your original files.")
    ap.add_argument("--species", default=str(HERE / "species.csv"))
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--limit", type=int, default=0, help="Only do this many photos (for a test).")
    ap.add_argument("--download-only", action="store_true", help="Just download the AI model.")
    ap.add_argument("--status-file", help="Write progress here (used by the Wildlife Sorter app).")
    ap.add_argument("--name-tag", help="Added to a file name that already exists (e.g. the year).")
    ap.add_argument("--region", choices=list(REGIONS),
                    help="Only consider animals of this area. If left out you are asked (on a Mac).")
    ap.add_argument("--progress-offset", type=int, default=0, help=argparse.SUPPRESS)
    ap.add_argument("--progress-total", type=int, default=0, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)

    def report(text):
        if not args.status_file:
            return
        try:
            tmp = args.status_file + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text + "\n")
            os.replace(tmp, args.status_file)
        except Exception:
            pass

    if args.download_only:
        labels = load_labels(args.species)
        Classifier(args.model, labels, HERE / "cache")
        print("Model ready.")
        return

    if len(args.sources) < 2 and not args.output:
        ap.error("give at least one source folder and an output folder")
    if args.output is None:
        args.output = args.sources.pop()
    sources = [Path(s).expanduser() for s in args.sources]
    out = Path(args.output).expanduser()
    for s in sources:
        if not s.is_dir():
            sys.exit(f"Folder not found: {s}")
    out.mkdir(parents=True, exist_ok=True)
    try:
        tidy_library(out, args.species)
    except Exception as e:
        print(f"WARNING: could not tidy the library folders: {e}")

    region = args.region
    if region is None:
        region = ask_region([s.name for s in sources])
        if region is None:
            print("Cancelled.")
            report("DONE\nCancelled - nothing was sorted.")
            return
    labels = load_labels(args.species, region)
    n_animals = sum(1 for l in labels if l.is_animal)
    print(f"Region: {REGIONS[region]} ({n_animals} species)")

    log_path = out / LOG_NAME
    done = read_log(log_path)
    print("Looking for photos...")
    report("FINDING")
    todo = [p for p in find_photos(sources, out) if str(p) not in done]
    # RAW + JPG pairs (same name): look at the JPG only and keep the RAW with it
    companions = {}
    jpg_of = {(p.parent, p.stem.lower()): p for p in todo if p.suffix.lower() in (".jpg", ".jpeg")}
    keep = []
    for p in todo:
        j = jpg_of.get((p.parent, p.stem.lower())) if p.suffix.lower() in RAW_EXTS else None
        if j is not None:
            companions.setdefault(j, []).append(p)
        else:
            keep.append(p)
    todo = keep
    if args.limit:
        todo = todo[:args.limit]
    print(f"{len(done)} photos already done earlier, {len(todo)} to do now.")
    if not todo:
        print("Nothing to do.")
        report("DONE\nNo new photos to sort - this folder was already done." if done
               else "DONE\nNo photos (JPG, HEIC, TIFF or RAW) were found in this folder.")
        return
    report(f"LOADING 0 {len(todo)}")

    exif_cmd = find_exiftool()
    exif = ExifTool(exif_cmd) if exif_cmd else None
    if not exif:
        print("WARNING: exiftool not found - photos will be sorted but keywords not added.")

    # Keep the AI models loaded between the folders of a queue (saves a minute per folder)
    ckey = (args.model, region, args.species)
    if _MODELS.get("clf_key") == ckey:
        clf = _MODELS["clf"]
    else:
        clf = Classifier(args.model, labels, HERE / "cache")
        _MODELS.update(clf=clf, clf_key=ckey)
    report(f"LOADING 0 {len(todo)}")
    if "detector" in _MODELS:
        detector, detector_problem = _MODELS["detector"], _MODELS["detector_problem"]
    else:
        try:
            detector = AnimalDetector(HERE / "cache", clf.device)
            detector_problem = ""
        except Exception as e:
            print(f"WARNING: MegaDetector not available ({e}) - using the old method.")
            detector = None
            detector_problem = f"{type(e).__name__}: {e}"[:200]
        _MODELS.update(detector=detector, detector_problem=detector_problem)

    mine = None                     # learnt from my own sorted photos (made by "Let the AI look again")
    try:
        mine = MyPhotos.load()
        if mine is not None and mine.share_needed > 1:
            mine = None
    except Exception as e:
        print(f"could not read what was learnt from my photos: {e}")
        mine = None
    by_name = {l.common: l for l in labels if l.is_animal}

    new_log = not log_path.exists()
    log_f = open(log_path, "a", newline="", encoding="utf-8")
    log = csv.DictWriter(log_f, fieldnames=LOG_FIELDS)
    if new_log:
        log.writeheader()

    # Load images in background threads while the AI works on the previous batch.
    def safe_load(p):
        try:
            return p, load_image(p), None
        except Exception as e:
            return p, None, e

    cores = os.cpu_count() or 4
    pool = ThreadPoolExecutor(max_workers=max(2, cores // 2 if _GENTLE["on"] else cores - 2))
    q = queue.Queue(maxsize=4)

    def producer():
        for i in range(0, len(todo), args.batch):
            q.put(list(pool.map(safe_load, todo[i:i + args.batch])))
        q.put(None)

    threading.Thread(target=producer, daemon=True).start()

    counts, n, start = {}, 0, time.time()
    try:
        while True:
            items = q.get()
            if items is None:
                break
            good = [(p, im) for p, im, err in items if im is not None]
            for p, im, err in items:
                if err is not None:
                    print(f"  could not read {p.name}: {err}")
                    log.writerow({"source": str(p), "status": "unreadable"})
            if detector:
                kinds, groups = [], []
                for _, im in good:
                    try:
                        kind, boxes = decide(detector.detect(im))
                    except Exception as e:
                        print(f"  detector failed on a photo: {e}")
                        kind, boxes = "animal", [("animal", 1.0, (0.0, 0.0, 1.0, 1.0))]
                    if kind == "animal" and boxes and max(c for _, c, _ in boxes) < 0.5:
                        # the detector is only half sure (a fence pole, a bush...): look at the
                        # whole photo too - a landscape is not an aardwolf
                        try:
                            pw = clf.probs_all([(im, 1.0)])
                            amask = clf.torch.tensor([l.is_animal for l in labels])
                            no_p = float(pw.masked_fill(amask, 0).sum())
                            if no_p >= 0.5:
                                kind = labels[int(pw.masked_fill(amask, 0).argmax())].common
                                boxes = []
                        except Exception as e:
                            print(f"  could not look at the whole photo: {e}")
                    kinds.append(kind)
                    groups.append([(close_up(im, bx), conf) for _, conf, bx in boxes])
                fps, nots, alsos = [], [], []
                results = clf.classify_groups(groups, embeddings=fps if mine is not None else None,
                                              nothing=nots, also=alsos)
            else:
                results = clf.classify([im for _, im in good]) if good else []
                kinds = ["animal"] * len(good)
                fps, nots, alsos = [], [], []
            fps = fps + [None] * (len(good) - len(fps))
            nots = nots + [(0.0, "")] * (len(good) - len(nots))
            alsos = alsos + [[] for _ in range(len(good) - len(alsos))]
            for (src, _), top, kind, fp, (no_p, no_name), also_i in zip(good, results, kinds, fps, nots, alsos):
                if kind == "animal" and top and no_p >= 0.6:
                    # the 'animal' looks much more like a boat, the sea, a building...
                    kind = no_name or "No animal found"
                if kind != "animal" or not top:
                    lab = Label("_No animal", kind if kind != "animal" else "No animal found", "")
                    status, folder = "no animal", out / "_No animal" / safe_name(lab.common)
                    top = [(-1, 1.0)]
                else:
                    best_i, best_p = top[0]
                    lab = labels[best_i]
                    if not lab.is_animal:
                        status, folder = "no animal", out / "_No animal"
                    elif sure_enough(top, labels, args.threshold):
                        status, folder = "sorted", out / safe_name(lab.group) / lab.folder
                        if mine is not None and fp is not None and mine.strongly_other(fp, lab.common):
                            t = mine.correct(fp, lab.common,
                                             [labels[i].common for i, _ in top if labels[i].is_animal])
                            if t in by_name:           # my photos are very sure it is this one
                                lab = by_name[t]
                                folder = out / safe_name(lab.group) / lab.folder
                            else:                      # my photos disagree: let Willie decide
                                status, folder = "check", out / "_Check me" / lab.folder
                    else:
                        status, folder = "check", out / "_Check me" / lab.folder
                        if mine is not None and fp is not None:
                            t = mine.agrees(fp, [labels[i].common for i, _ in top if labels[i].is_animal])
                            if t in by_name:
                                lab = by_name[t]
                                status, folder = "sorted", out / safe_name(lab.group) / lab.folder
                best_p = top[0][1]

                first_dest = None
                for f in [src] + companions.get(src, []):
                    dest = ""
                    if not args.no_copy:
                        folder.mkdir(parents=True, exist_ok=True)
                        if first_dest is not None and not first_dest.with_suffix(f.suffix).exists():
                            d = first_dest.with_suffix(f.suffix)     # RAW keeps the same name as its JPG
                        else:
                            d = unique_destination(folder, f, args.name_tag)
                        if args.move:
                            shutil.move(str(f), d)
                        else:
                            shutil.copy2(f, d)
                        sidecar = f.with_suffix(".xmp")       # bring Lightroom edits along
                        if sidecar.exists() and f.suffix.lower() in RAW_EXTS:
                            (shutil.move if args.move else shutil.copy2)(str(sidecar), d.with_suffix(".xmp"))
                        dest = str(d)
                        if first_dest is None:
                            first_dest = d

                    if exif:
                        kws = lab.keywords()
                        if status == "sorted":       # the other animals in the photo: findable too
                            for ai in also_i:
                                if labels[ai].is_animal and labels[ai].common != lab.common:
                                    kws = kws + [k for k in labels[ai].keywords() if k not in kws]
                        if status == "check":
                            kws = kws + ["CHECK ID"]
                        try:
                            if dest:
                                exif.add_keywords(Path(dest), kws)
                            if args.tag_originals and not args.move:
                                exif.add_keywords(f, kws)
                        except Exception as e:
                            print(f"  keywords failed for {f.name}: {e}")

                    row = {"source": str(f), "copy": dest, "group": lab.group,
                           "species": lab.common, "scientific_name": lab.scientific,
                           "confidence": f"{best_p:.2f}", "status": status}
                    for k, (i, pr) in zip(["second", "third"], top[1:]):
                        row[f"{k}_guess"], row[f"{k}_confidence"] = labels[i].common, f"{pr:.2f}"
                    log.writerow(row)
                if status == "sorted":
                    key = lab.common
                elif status == "no animal":
                    key = f"[no animal: {lab.common}]"
                else:
                    key = f"[{status}]"
                counts[key] = counts.get(key, 0) + 1

            n += len(items)
            log_f.flush()
            rate = n / max(time.time() - start, 1e-6)
            grand = max(args.progress_total, args.progress_offset + len(todo))
            done_all = args.progress_offset + n
            left = (grand - done_all) / rate if rate else 0
            eta = f"{int(left // 3600)}h {int(left % 3600 // 60)}m"
            print(f"\r{n}/{len(todo)} photos  |  {rate:.1f} per second  |  "
                  f"about {eta} left   ", end="", flush=True)
            report(f"RUN {done_all} {grand} {eta}")
            _gentle_pause()
    except KeyboardInterrupt:
        print("\nStopped. Run again to carry on where you left off.")
    finally:
        log_f.close()
        if exif:
            exif.close()
        pool.shutdown(wait=False, cancel_futures=True)

    print("\n\nDone. Summary:")
    summary = sorted(counts.items(), key=lambda kv: -kv[1])
    for k, v in summary:
        print(f"  {v:6d}  {k}")
    lines = [f"{v}  {k.replace('[check]', 'Check me (not sure)').replace('[no animal: ', 'No animal: ').replace(']', '')}"
             for k, v in summary]
    extra = f"\n... and {len(lines) - 12} more species" if len(lines) > 12 else ""
    warn = (f"\n\nNOTE for Claude: MegaDetector did not work: {detector_problem}"
            if detector_problem else "")
    report(f"DONE\nSorted {n} photos  (region: {REGIONS[region]}).\n\n" + "\n".join(lines[:12]) + extra + warn)
    print(f"\nSorted photos are in: {out}")
    print(f"Full list (with second and third guesses): {log_path}")



# ============================================================================= app mode
# The Desktop app only hands over the dropped folders; every question is asked from here,
# so improvements arrive with the automatic update (no rebuilding of the app needed).
SKIP_FILES = {"_progress.txt", "_progress.txt.tmp", "_program_output.txt", LOG_NAME, ".DS_Store"}


def _osa(script):
    """Run AppleScript; return (ok, output)."""
    full = "with timeout of 86400 seconds\nactivate\n" + script + "\nend timeout"
    try:
        r = subprocess.run(["osascript", "-e", full], capture_output=True, text=True, timeout=86400)
    except Exception as e:
        return False, str(e)
    return r.returncode == 0, (r.stdout if r.returncode == 0 else r.stderr).strip()


def _q(text):
    return '"' + text.replace("\\", "\\\\").replace('"', "'") + '"'


def ask(text, buttons, default, cancel=None):
    """Show a window with buttons; return the button pressed, or None for Cancel."""
    script = ("return button returned of (display dialog " + _q(text).replace("\n", '" & return & "') +
              " buttons {" + ", ".join(_q(b) for b in buttons) + "} default button " + _q(default) +
              ((" cancel button " + _q(cancel)) if cancel else "") + ' with title "Wildlife Sorter")')
    ok, out = _osa(script)
    return out if ok else None


def tell(text):
    ask(text, ["OK"], "OK")


def is_sorted_folder(p):
    return " - Sorted" in Path(p).name


def _set_status(status_file, text):
    if status_file:
        tmp = status_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        os.replace(tmp, status_file)


def _read_status(status_file):
    try:
        return Path(status_file).read_text(encoding="utf-8")
    except Exception:
        return ""


def _load_settings():
    try:
        return json.loads((HERE / "settings.json").read_text())
    except Exception:
        return {}


def _save_settings(settings):
    try:
        (HERE / "settings.json").write_text(json.dumps(settings, indent=2))
    except Exception:
        pass


def _drive_of(p):
    """Name of the external drive a path is on, or None for this Mac itself (incl. iCloud Drive)."""
    try:
        parts = Path(p).resolve().parts
    except Exception:
        parts = Path(p).parts
    return parts[2] if len(parts) > 2 and parts[1] == "Volumes" else None


def _drive_label(p):
    d = _drive_of(p)
    return f'the external drive "{d}"' if d else "this Mac (iCloud Drive)"


def _move_library(old, new):
    """Move everything in the old library into the new one (e.g. from the Mac to the external drive)."""
    old, new = Path(old), Path(new)
    new.mkdir(parents=True, exist_ok=True)
    files = [Path(r) / f for r, _, fs in os.walk(old) for f in fs if f != ".DS_Store"]
    for k, f in enumerate(files, 1):
        d = new / f.relative_to(old)
        d.parent.mkdir(parents=True, exist_ok=True)
        if d.exists() and f.suffix.lower() != ".csv":
            d = _merge_target(d.parent, f, "moved")
        if f.suffix.lower() == ".csv" and d.exists():     # two lists: add the rows of the old one
            with open(f, encoding="utf-8") as src_f, open(d, "a", encoding="utf-8") as dst_f:
                next(src_f, None)
                dst_f.write(src_f.read())
            os.remove(f)
        else:
            shutil.move(str(f), str(d))
    for csv_file in new.glob("*.csv"):                    # the lists now point to the new place
        try:
            t = csv_file.read_text(encoding="utf-8")
            csv_file.write_text(t.replace(str(old.resolve()), str(new.resolve())).replace(str(old), str(new)),
                                encoding="utf-8")
        except Exception:
            pass
    for root, dirs, fs in os.walk(old, topdown=False):
        for f in fs:
            if f == ".DS_Store":
                try:
                    os.remove(os.path.join(root, f))
                except OSError:
                    pass
        try:
            os.rmdir(root)
        except OSError:
            pass
    return len(files)


def get_library(near_folder):
    """The one Wildlife Library. First time: created next to the dropped folder. When the photos
    are on another drive than the library, ask where the sorted copies should go."""
    settings = _load_settings()
    here_lib = Path(near_folder).parent / "Wildlife Library"
    lib = Path(settings["library"]) if settings.get("library") else None

    def use(new_lib):
        new_lib.mkdir(parents=True, exist_ok=True)
        settings["library"] = str(new_lib.resolve())
        _save_settings(settings)
        return new_lib

    if settings.get("library_chosen") and lib is not None:
        if is_moving():
            tell("Your sorted photos are being moved to another disc right now.\n\n"
                 "Please sort these photos when the move has finished.")
            return None
        if lib.exists():
            return lib
        tell(f"Your sorted photos are kept on {_drive_label(lib)}:\n{lib}\n\nbut that disc cannot be "
             "found. Please connect it and try again.")
        return None
    if lib is not None and lib.exists():
        if _drive_of(near_folder) == _drive_of(lib):
            return lib
        # the photos are on another drive than the library
        if (here_lib / LOG_NAME).exists():
            ans = ask(f"These photos are on {_drive_label(near_folder)}, and there is a Wildlife Library "
                      f"there:\n{here_lib}\n\nUse that library?",
                      ["Cancel", "Keep my library", "Use this library"], "Use this library", "Cancel")
            if not ans:
                return None
            return lib if ans == "Keep my library" else use(here_lib)
        ans = ask(f"These photos are on {_drive_label(near_folder)}, but your Wildlife Library is on "
                  f"{_drive_label(lib)}:\n{lib}\n\nWhere should the sorted photos go?\n\n"
                  f"On the drive: a Wildlife Library is made next to your photos:\n{here_lib}",
                  ["Cancel", "Keep my library", "On the drive"], "On the drive", "Cancel")
        if not ans:
            return None
        if ans == "Keep my library":
            return lib
        n_old = sum(1 for r, _, fs in os.walk(lib) for f in fs
                    if Path(f).suffix.lower() in PHOTO_EXTS | RAW_EXTS)
        if n_old:
            mv = ask(f"Your library on {_drive_label(lib)} already holds {n_old} photos.\n\n"
                     "Move them to the new library on the drive, so all your animals are together in "
                     "one place? (They are copies - your original photos are not touched.)",
                     ["Leave them", "Move them"], "Move them")
            if mv == "Move them":
                _move_library(lib, here_lib)
        return use(here_lib)
    if lib is not None and not lib.exists():
        ans = ask(f"Your Wildlife Library was here:\n{lib}\n\nbut it cannot be found (is the drive "
                  f"connected?).\n\nStart a new library here instead?\n{here_lib}",
                  ["Cancel", "New library here"], "New library here", "Cancel")
    else:
        ans = ask("All sorted photos go into one Wildlife Library - every animal in one folder, "
                  f"from all years together.\n\nThe library will be made here:\n{here_lib}",
                  ["Cancel", "OK"], "OK", "Cancel")
    if not ans:
        return None
    return use(here_lib)


def _forget_folder(lib, folder):
    """'Sort again': remove the earlier copies of this folder's photos from the library
    (only the copies - the original photos are never touched)."""
    log = lib / LOG_NAME
    if not log.exists():
        return 0
    prefix = str(folder) + os.sep
    with open(log, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    keep, removed = [], 0
    for r in rows:
        # photos Willie checked himself, and the rubbish he deleted, stay as they are
        if (r.get("source") or "").startswith(prefix) and r.get("status") not in ("checked", "deleted"):
            c = r.get("copy") or ""
            for x in (c, str(Path(c).with_suffix(".xmp")) if c else ""):
                if x and Path(x).is_file() and Path(x).resolve().is_relative_to(lib.resolve()):
                    try:
                        os.remove(x)
                    except OSError:
                        pass
            removed += 1
        else:
            keep.append(r)
    with open(log, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=LOG_FIELDS)
        w.writeheader()
        for r in keep:
            w.writerow({k: r.get(k, "") for k in LOG_FIELDS})
    for root, dirs, files in os.walk(lib, topdown=False):      # drop folders that became empty
        if root != str(lib) and not [x for x in os.listdir(root) if x != ".DS_Store"]:
            try:
                for x in os.listdir(root):
                    os.remove(os.path.join(root, x))
                os.rmdir(root)
            except OSError:
                pass
    return removed


def app_sort(folder, status_file):
    folder = Path(folder)
    name = folder.name
    lib = get_library(folder)
    if lib is None:
        return f"{name}: skipped.", None
    choice = ask(f'Sort the photos in  "{name}"  into your Wildlife Library?\n\nLibrary: {lib}\n\n'
                 "Copies go straight into the right animal folders. Your original photos are not "
                 "changed. You can press Stop at any time and drop the folder again later to carry on.",
                 ["Cancel", "Test 200 photos", "Sort"], "Sort", "Cancel")
    if not choice:
        return f"{name}: skipped.", None
    # sorted before?
    prefix = str(folder) + os.sep
    done_before = 0
    if (lib / LOG_NAME).exists():
        with open(lib / LOG_NAME, newline="", encoding="utf-8") as f:
            done_before = sum(1 for r in csv.DictReader(f) if (r.get("source") or "").startswith(prefix))
    if done_before:
        again = ask(f'{done_before} photos from "{name}" are already in the library.\n\n'
                    "Carry on: only sort the photos that are not in the library yet.\n"
                    "Sort again: take this folder's photos out of the library and sort them again "
                    "with the newest version. (Photos you checked or moved yourself, and photos you "
                    "deleted, stay as they are.)", ["Cancel", "Sort again", "Carry on"], "Carry on", "Cancel")
        if not again:
            return f"{name}: skipped.", None
        if again == "Sort again":
            try:
                tidy_library(lib)
            except Exception as e:
                print(f"WARNING: could not tidy the library: {e}")
            _forget_folder(lib, folder)
    argv = [str(folder), str(lib), "--status-file", status_file, "--name-tag", name]
    if choice == "Test 200 photos":
        argv += ["--limit", "200"]
    try:
        main(argv)
    except SystemExit as e:
        mark_folder(folder, lib)
        return f"{name}: {e}", None
    left = mark_folder(folder, lib)
    text = _read_status(status_file)
    text = text.split("\n", 1)[1].strip() if text.startswith("DONE") else "finished."
    tag = ("\n\nThe folder now has a green \"Sorted\" tag in Finder." if left == 0 else
           f"\n\n{left} photos still to do - the folder has an orange \"Partly sorted\" tag in Finder."
           if left else "")
    return f"{name}  ->  Wildlife Library:\n{text}{tag}", lib


def _merge_target(dest_dir, src_file, tag):
    """Never overwrite: same file name from another year gets the year added."""
    d = dest_dir / src_file.name
    if not d.exists():
        return d
    d = dest_dir / f"{src_file.stem} ({tag}){src_file.suffix}"
    n = 2
    while d.exists():
        d = dest_dir / f"{src_file.stem} ({tag} {n}){src_file.suffix}"
        n += 1
    return d


def app_merge(folders, status_file):
    """Older '<year> - Sorted' folders: move their photos into the Wildlife Library."""
    lib = get_library(folders[0])
    if lib is None:
        return "Merge cancelled.", None
    names = ", ".join(Path(f).name for f in folders)
    ans = ask(f"Merge  {names}  into your Wildlife Library?\n\nLibrary: {lib}\n\n"
              "The photos are MOVED out of the sorted folder(s) into the right animal folders, so they "
              "are not stored twice. Your original photos are not touched.",
              ["Cancel", "Merge"], "Merge", "Cancel")
    if not ans:
        return "Merge cancelled.", None

    # what to move
    jobs = []
    for f in folders:
        f = Path(f)
        tag = f.name.split(" - Sorted")[0]
        for root, dirs, files in os.walk(f):
            for fn in files:
                p = Path(root) / fn
                if fn in SKIP_FILES or fn.startswith(".") or p.suffix.lower() == ".xmp":
                    continue
                jobs.append((f, tag, p))
    total, moved = len(jobs), 0
    log_rows, start = [], time.time()
    for k, (f, tag, p) in enumerate(jobs, 1):
        rel_dir = p.parent.relative_to(f)
        dest_dir = lib / rel_dir
        dest_dir.mkdir(parents=True, exist_ok=True)
        d = _merge_target(dest_dir, p, tag)
        shutil.move(str(p), str(d))
        side = p.with_suffix(".xmp")
        if side.exists():
            shutil.move(str(side), str(d.with_suffix(".xmp")))
        moved += 1
        log_rows.append((str(p), str(d)))
        if k % 25 == 0 or k == total:
            _set_status(status_file, f"RUN {k} {total} merging")
    # keep the logs, with the new places of the photos
    new_place = dict(log_rows)
    lib_log = lib / LOG_NAME          # the same list the sorter uses, so "Carry on" knows them
    new_file = not lib_log.exists()
    with open(lib_log, "a", newline="", encoding="utf-8") as out_f:
        w = csv.DictWriter(out_f, fieldnames=LOG_FIELDS)
        if new_file:
            w.writeheader()
        for f in folders:
            f = Path(f)
            log = f / LOG_NAME
            if log.exists():
                with open(log, newline="", encoding="utf-8") as in_f:
                    for row in csv.DictReader(in_f):
                        row["copy"] = new_place.get(row.get("copy") or "", row.get("copy") or "")
                        w.writerow({k: row.get(k, "") for k in LOG_FIELDS})
    # tidy up: move leftover log files to the library and remove the now-empty sorted folders
    for f in folders:
        f = Path(f)
        keep = lib / "_logs" / f.name
        for fn in SKIP_FILES:
            if (f / fn).exists() and fn != ".DS_Store":
                keep.mkdir(parents=True, exist_ok=True)
                shutil.move(str(f / fn), str(keep / fn))
        for root, dirs, files in os.walk(f, topdown=False):
            for fn in files:
                if fn == ".DS_Store":
                    try:
                        os.remove(os.path.join(root, fn))
                    except OSError:
                        pass
            try:
                os.rmdir(root)
            except OSError:
                pass
    try:
        tidy_library(lib)          # merged English folder names -> "English - Afrikaans"
    except Exception as e:
        print(f"WARNING: could not tidy the library: {e}")
    species = sum(1 for g in lib.iterdir() if g.is_dir() and not g.name.startswith("_")
                  for s_ in g.iterdir() if s_.is_dir())
    return (f"Merged {moved} photos from {names} into the Wildlife Library.\n"
            f"The library now has {species} species folders.\n\n{lib}"), lib


def _in_library(p):
    lib = _load_settings().get("library")
    try:
        rp = Path(p).resolve()
        if lib:
            lr = Path(lib).resolve()
            if rp == lr or lr in rp.parents:
                return True
        return rp.name == "Wildlife Library" and (rp / LOG_NAME).exists()
    except Exception:
        return False


def start_viewer_in_background():
    out = open(HERE / "_viewer_output.txt", "w")
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--viewer"], cwd=str(HERE),
                     stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                     start_new_session=True)



# ----------------------------------------------------------------------------- queue
def _has_photos_directly(folder):
    try:
        return any(f.is_file() and f.suffix.lower() in PHOTO_EXTS | RAW_EXTS for f in folder.iterdir())
    except OSError:
        return False


def _subfolders(folder):
    out = []
    try:
        for d in sorted(folder.iterdir(), key=lambda x: x.name.lower()):
            if (d.is_dir() and not d.name.startswith(".") and d.name != "Wildlife Library"
                    and " - Sorted" not in d.name
                    and not d.name.endswith((".photoslibrary", ".lrlibrary", ".lrdata"))
                    and not _in_library(d)):
                out.append(d)
    except OSError:
        pass
    return out


def _count_todo(folder, lib):
    """Roughly how many photos of this folder are not in the library yet (RAW+JPG pairs count once)."""
    done = read_log(Path(lib) / LOG_NAME)
    seen = set()
    for p in find_photos([folder], Path(lib)):
        if str(p) in done:
            continue
        seen.add((str(p.parent), p.stem.lower()))
    return len(seen)



# ----------------------------------------------------------------------------- Finder tags
TAG_DONE, TAG_PART = "Sorted", "Partly sorted"
_TAG_ATTR = "com.apple.metadata:_kMDItemUserTags"


def _read_tags(folder):
    import plistlib
    try:
        r = subprocess.run(["xattr", "-px", _TAG_ATTR, str(folder)], capture_output=True, text=True)
        if r.returncode != 0:
            return []
        return plistlib.loads(bytes.fromhex("".join(r.stdout.split())))
    except Exception:
        return []


def _put_tag(folder, done):
    import plistlib
    tags = [t for t in _read_tags(folder) if t.split("\n")[0] not in (TAG_DONE, TAG_PART)]
    tags.append(f"{TAG_DONE}\n2" if done else f"{TAG_PART}\n7")   # 2 = green, 7 = orange
    data = plistlib.dumps(tags, fmt=plistlib.FMT_BINARY).hex()
    subprocess.run(["xattr", "-wx", _TAG_ATTR, data, str(folder)], capture_output=True)


def mark_folder(folder, lib):
    """Put a coloured Finder tag on a photo folder AND on every folder inside it that has photos:
    green 'Sorted' when every photo in it is in the library, orange 'Partly sorted' otherwise.
    The person's own tags are kept. -> how many photos of `folder` are not sorted yet."""
    folder = Path(folder)
    try:
        done = read_log(Path(lib) / LOG_NAME)
        todo = {}                                   # folder -> set of (dir, stem) not sorted yet
        has = set()                                 # folders with photos somewhere inside
        for p in find_photos([folder], Path(lib)):
            d = p.parent
            chain = []
            while True:
                chain.append(d)
                if d == folder or folder not in d.parents:
                    break
                d = d.parent
            has.update(chain)
            if str(p) not in done:
                for c in chain:
                    todo.setdefault(c, set()).add((str(p.parent), p.stem.lower()))
        for d in sorted(has, key=lambda x: len(x.parts), reverse=True):
            try:
                _put_tag(d, not todo.get(d))
            except Exception as e:
                print(f"Could not tag {d}: {e}")
        if folder not in has:
            _put_tag(folder, True)
        return len(todo.get(folder, ()))
    except Exception as e:
        print(f"Could not tag {folder}: {e}")
        return None

def _ask_regions(folders):
    """No longer asked: every folder uses all of southern Africa (see ask_region)."""
    return {f: "all" for f in folders}


def _ask_regions_old(folders):
    """Region for each folder: one choice for all, or asked per folder (all questions up front)."""
    ok, picked = _osa('return (choose from list {"Kruger Park - for all folders", '
                      '"Kgalagadi - for all folders", "All of southern Africa - for all folders", '
                      '"Let me choose for each folder"} with title "Wildlife Sorter - Region" '
                      'with prompt "Where were these photos taken?" '
                      'default items {"Let me choose for each folder"}) as text')
    if not ok or not picked or picked == "false":
        return None
    if picked.startswith("Kruger"):
        return {f: "kruger" for f in folders}
    if picked.startswith("Kgalagadi"):
        return {f: "kgalagadi" for f in folders}
    if picked.startswith("All of"):
        return {f: "all" for f in folders}
    regions = {}
    for f in folders:                           # all questions now, so the night is unattended
        r = ask_region([f.name])
        if r is None:
            return None
        regions[f] = r
    return regions


def app_queue(folders, status_file):
    """Several folders: ask everything first, then sort them one after another, unattended."""
    lib = get_library(folders[0])
    if lib is None:
        return ["Nothing was sorted."], None
    names = [f.name for f in folders]
    shown = "\n".join("-  " + n for n in names[:14]) + (f"\n-  ... and {len(names) - 14} more" if len(names) > 14 else "")
    go = ask(f"Sort these {len(folders)} folders into your Wildlife Library, one after the other?\n\n{shown}\n\n"
             "This can take many hours - you can leave the Mac to it (also overnight). It stays awake "
             "while sorting. If it goes to sleep anyway (lid closed), it simply carries on when you "
             "open it again. Folders that were sorted before carry on where they stopped.\n\n"
             + ("While it sorts you can drop more folders on Wildlife Sorter - they are added to the list.\n\n"
                if _RUNNER.get("ran") else "") +
             "Your original photos are not changed.",
             ["Cancel", "Sort all"], "Sort all", "Cancel")
    if not go:
        return ["Nothing was sorted."], None
    # sorted before? then: carry on, or sort them again with the newest version
    done_before = 0
    if (lib / LOG_NAME).exists():
        prefixes = tuple(str(f) + os.sep for f in folders)
        with open(lib / LOG_NAME, newline="", encoding="utf-8") as fh:
            done_before = sum(1 for r in csv.DictReader(fh) if (r.get("source") or "").startswith(prefixes))
    if done_before:
        again = ask(f"{done_before:,} photos from these folders are already in the library.\n\n"
                    "Carry on: only sort the photos that are not in the library yet.\n"
                    "Sort again: take these folders' photos out of the library and sort them again "
                    "with the newest version. (Photos you checked or moved yourself, and photos you "
                    "deleted, stay as they are.)", ["Cancel", "Sort again", "Carry on"], "Carry on", "Cancel")
        if not again:
            return ["Nothing was sorted."], None
        if again == "Sort again":
            try:
                tidy_library(lib)
            except Exception as e:
                print(f"WARNING: could not tidy the library: {e}")
            for f in folders:
                _forget_folder(lib, f)
    regions = _ask_regions(folders)
    if regions is None:
        return ["Nothing was sorted."], None
    return _run_jobs([[f, regions[f]] for f in folders], lib, status_file), lib


def _run_jobs(jobs, lib, status_file, done_already=0):
    """Sort [folder, region] jobs one after another. Folders dropped on the app while it is busy
    are picked up between folders (see _pick_up_added). Returns one line per folder."""
    _set_status(status_file, "FINDING")
    counts = {}
    for f, _ in jobs:
        counts[f] = _count_todo(f, lib)
    grand = done_already + sum(counts.values())
    results, offset, t0, i, n_folders = [], done_already, time.time(), 0, 0
    while True:
        while i < len(jobs):
            f, region = jobs[i]
            i += 1
            n_folders += 1
            if counts[f] == 0:
                mark_folder(f, lib)
                results.append(f"{f.name}: already in the library.  (green tag)")
            else:
                argv = [str(f), str(lib), "--status-file", status_file, "--name-tag", f.name,
                        "--region", region, "--progress-offset", str(offset), "--progress-total", str(grand)]
                try:
                    main(argv)
                    text = _read_status(status_file)
                    first = text.split("\n")[1].strip() if text.startswith("DONE") and "\n" in text else "finished."
                    results.append(f"{f.name}: {first}")
                except SystemExit as e:
                    results.append(f"{f.name}: {e}")
                except KeyboardInterrupt:
                    _STOP["now"] = True
                    results.append(f"{f.name}: stopped.")
                except Exception as e:              # one bad folder must not stop the night
                    results.append(f"{f.name}: problem - {type(e).__name__}: {e}"[:300])
                mark_folder(f, lib)
                offset += counts[f]
            if _STOP["now"]:
                break
            grand += _pick_up_added(jobs, counts, lib, status_file)
        if _STOP["now"]:
            waiting = len(jobs) - i + len(_take_added(lock=True))
            results.append("Stopped - drop the folders again later to carry on."
                           + (f"  ({waiting} folders on the list were not started.)" if waiting else ""))
            break
        added = _pick_up_added(jobs, counts, lib, status_file)
        if not added and i >= len(jobs):
            break
        grand += added
    hours = (time.time() - t0) / 3600
    if n_folders > 1:
        results.insert(0, f"Sorted {n_folders} folders in {int(hours)}h {int(hours % 1 * 60)}m.")
    return results


# ----------------------------------------------------------------------------- drop while busy
# The app hands every drop to a new copy of this program. The first one holds _runner.lock and
# sorts; a copy started while it is busy asks its questions, puts its folders in
# _more_folders.jsonl and stops. The sorting copy picks them up between folders.
RUNNER_LOCK = HERE / "_runner.lock"
RUNNER_PID = HERE / "_runner.pid"
ADDED_FILE = HERE / "_more_folders.jsonl"
ADDED_LOCK = HERE / "_more_folders.lock"
_RUNNER = {"fh": None}


def _become_runner():
    """True when this copy is now the one that sorts (no other copy is sorting)."""
    import fcntl
    fh = open(RUNNER_LOCK, "a")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return False
    _RUNNER["fh"] = fh
    _RUNNER["ran"] = True
    try:
        RUNNER_PID.write_text(str(os.getpid()))
    except OSError:
        pass
    return True


def _stop_being_runner():
    fh = _RUNNER.get("fh")
    if fh:
        try:
            if RUNNER_PID.read_text().strip() == str(os.getpid()):
                RUNNER_PID.unlink()
        except OSError:
            pass
        fh.close()                  # releases the lock: a copy waiting with new folders may take over
        _RUNNER["fh"] = None


class _AddedLock:
    def __enter__(self):
        import fcntl
        self.fh = open(ADDED_LOCK, "a")
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        self.fh.close()


def _take_added(lock=False):
    """Read and empty the list of folders dropped while busy -> [[Path, region], ...]."""
    if lock:
        with _AddedLock():
            return _take_added()
    try:
        lines = ADDED_FILE.read_text(encoding="utf-8").splitlines()
        ADDED_FILE.unlink()
    except OSError:
        return []
    out, seen = [], set()
    for ln in lines:
        try:
            d = json.loads(ln)
            if d["folder"] not in seen:          # the same folder dropped twice: sort it once
                seen.add(d["folder"])
                out.append([Path(d["folder"]), d.get("region") or "all"])
        except Exception:
            pass
    return out


def _pick_up_added(jobs, counts, lib, status_file):
    """Add folders dropped while busy to the end of the list; returns how many photos that adds."""
    new = _take_added(lock=True)
    pending = {str(f) for f, _ in jobs}
    photos = 0
    for f, region in new:
        if str(f) in pending or not f.is_dir():
            continue
        pending.add(str(f))
        jobs.append([f, region])
        counts[f] = _count_todo(f, lib)
        photos += counts[f]
    return photos


_STOP = {"now": False}


def _on_stop(signum, frame):
    """The app's Stop button: finish the current photo, tag the folder, then stop."""
    _STOP["now"] = True
    raise KeyboardInterrupt


def _seconds_since_you_used_the_mac():
    """How long since the last key press or mouse move (macOS); 0 if unknown."""
    try:
        out = subprocess.run(["ioreg", "-c", "IOHIDSystem", "-d", "4"], capture_output=True,
                             text=True, timeout=5).stdout
        m = re.search(r'"HIDIdleTime" = (\d+)', out)
        return int(m.group(1)) / 1e9 if m else 0
    except Exception:
        return 0


_GENTLE = {"on": False, "checked": 0.0, "busy": True}


def _share_the_mac():
    """Sort in the background: other programs come first, and the AI uses only part of the Mac.
    While someone is using the Mac it also takes short breaks, so the screen stays smooth."""
    _GENTLE["on"] = True
    try:
        os.nice(15)                 # lower priority: your own programs get the computer first
    except Exception:
        pass
    try:
        import torch
        torch.set_num_threads(max(2, (os.cpu_count() or 4) // 2))
    except Exception:
        pass


def _gentle_pause():
    """Called after every few photos: a short break while you are working on the Mac."""
    if not _GENTLE["on"]:
        return
    now = time.time()
    if now - _GENTLE["checked"] > 20:
        _GENTLE["busy"] = _seconds_since_you_used_the_mac() < 120
        _GENTLE["checked"] = now
    if _GENTLE["busy"]:
        time.sleep(0.4)


def _keep_awake():
    _share_the_mac()
    try:
        subprocess.Popen(["caffeinate", "-ims", "-w", str(os.getpid())],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def _expand(photo_dirs):
    """A folder with only sub-folders in it (e.g. all the years): offer to sort each one separately."""
    jobs = []
    for p in photo_dirs:
        subs = _subfolders(p)
        if len(subs) >= 2 and not _has_photos_directly(p):
            shown = ", ".join(d.name for d in subs[:8]) + (" ..." if len(subs) > 8 else "")
            how = ask(f'"{p.name}" contains {len(subs)} folders:\n{shown}\n\n'
                      "Sort each of these folders separately (one after the other), or everything "
                      "as one folder?", ["Cancel", "As one folder", "Each folder"], "Each folder", "Cancel")
            if not how:
                continue
            jobs += subs if how == "Each folder" else [p]
        else:
            jobs.append(p)
    return jobs


def app_add(paths, status_file):
    """Dropped while another copy is sorting: ask the questions now, then put the folders on its list.
    If that copy has just finished, sort them here instead."""
    lib_paths = [p for p in paths if _in_library(p)]
    if lib_paths:
        start_viewer_in_background()
    if any(is_sorted_folder(p) for p in paths):
        tell('Folders with " - Sorted" in the name can be merged when Wildlife Sorter has finished '
             "the folders it is busy with. Drop them again then.")
    photo_dirs = [p for p in paths if p not in lib_paths and not is_sorted_folder(p)]
    jobs = _expand(photo_dirs)
    if not jobs:
        return
    lib = _load_settings().get("library")
    names = [f.name for f in jobs]
    shown = "\n".join("-  " + n for n in names[:14]) + (f"\n-  ... and {len(names) - 14} more" if len(names) > 14 else "")
    word = "this folder" if len(jobs) == 1 else f"these {len(jobs)} folders"
    go = ask(f"Wildlife Sorter is busy sorting. Add {word} to the list?\n\n{shown}\n\n"
             "They are sorted after the folders that are busy now, into the same Wildlife Library:\n"
             f"{lib}\n\nYou can carry on with other things - and drop more folders any time.",
             ["Cancel", "Add to the list"], "Add to the list", "Cancel")
    if not go:
        return
    regions = _ask_regions(jobs)
    if regions is None:
        return
    with _AddedLock():
        if not _become_runner():                 # the usual case: the sorting copy picks them up
            with open(ADDED_FILE, "a", encoding="utf-8") as f:
                for j in jobs:
                    f.write(json.dumps({"folder": str(j), "region": regions[j]}) + "\n")
            return
        with open(ADDED_FILE, "a", encoding="utf-8") as f:   # it just finished: sort them here
            for j in jobs:
                f.write(json.dumps({"folder": str(j), "region": regions[j]}) + "\n")
    _keep_awake()
    try:
        import signal
        signal.signal(signal.SIGTERM, _on_stop)
    except Exception:
        pass
    _finish_as_runner([], None, status_file)


def _finish_as_runner(results, open_path, status_file):
    """Sort whatever was dropped meanwhile; when nothing is left, write the summary and let go."""
    while True:
        with _AddedLock():
            extra = _take_added()
            if not extra or _STOP["now"]:
                if extra:
                    results.append(f"({len(extra)} folders on the list were not started.)")
                final = "FINISHED\n" + ("\n\n".join(results) if results else "Nothing was sorted.")
                if open_path:
                    final += f"\nOPEN {open_path}"
                _set_status(status_file, final)
                _stop_being_runner()
                return
        lib = _load_settings().get("library")
        if not lib or not Path(lib).exists():
            lib = get_library(extra[0][0])
            if lib is None:
                continue
        lib = Path(lib)
        results += _run_jobs(extra, lib, status_file)
        open_path = open_path or lib


def show_finished(status_file, output_file=None):
    """The last window: summary, with 'Open folder'. (Shown by the program, so the app is free.)"""
    text = _read_status(status_file)
    if not text.startswith("FINISHED"):
        tail = ""
        if output_file:
            try:
                tail = "\n".join(Path(output_file).read_text(errors="replace").splitlines()[-15:])
            except OSError:
                pass
        ask("Something went wrong. Please send Claude a screenshot of this message:\n\n" + tail[-1500:],
            ["OK"], "OK")
        return
    open_path, shown = "", []
    for ln in text.strip().split("\n")[1:]:
        if ln.startswith("OPEN "):
            open_path = ln[5:]
        else:
            shown.append(ln)
    summary = "\n".join(shown)
    if len(summary) > 1800:
        summary = summary[:1800] + "\n..."
    subprocess.Popen(["afplay", "/System/Library/Sounds/Glass.aiff"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if ask("Finished!\n\n" + summary, ["Start screen", "Close"], "Close") == "Start screen":
        start_home_in_background()


def app_main(paths, status_file, two=False):
    """two=True: the new app (v3), which stays free for more drops while this sorts."""
    paths = [Path(p) for p in paths if Path(p).is_dir()]
    if is_moving():
        _set_status(status_file, "FINISHED\nYour sorted photos are being moved to another disc right now. "
                    "Please sort these photos when the move has finished.")
        return
    if two and not _become_runner():
        return app_add(paths, status_file)
    if not paths:
        _set_status(status_file, "FINISHED\nPlease drop a FOLDER onto Wildlife Sorter (not single photos).")
        if two:
            _stop_being_runner()
        return
    results, open_path = [], None
    # The Wildlife Library itself (or a folder in it) was dropped: open the library window
    lib_paths = [p for p in paths if _in_library(p)]
    if lib_paths:
        paths = [p for p in paths if p not in lib_paths]
        settings = _load_settings()
        if not settings.get("library") and lib_paths[0].name == "Wildlife Library":
            settings["library"] = str(lib_paths[0].resolve())
            _save_settings(settings)
        start_viewer_in_background()
        results.append("Your Wildlife Library is opening in your web browser.\n\n"
                       "There you can:\n"
                       "-  sort out the \"Check me\" photos\n"
                       "-  find photos (English or Afrikaans names)\n"
                       "-  see your species list\n\n"
                       "Click Close here - the library stays open in the browser.")
    _keep_awake()
    try:
        import signal
        signal.signal(signal.SIGTERM, _on_stop)
    except Exception:
        pass
    photo_dirs = [p for p in paths if not is_sorted_folder(p)]
    jobs = _expand(photo_dirs)
    if len(jobs) == 1:
        text, out = app_sort(jobs[0], status_file)
        results.append(text)
        open_path = out or open_path
    elif jobs:
        texts, out = app_queue(jobs, status_file)
        results += texts
        open_path = out or open_path
    merge = [p for p in paths if is_sorted_folder(p)]
    if merge:
        if any("(old" in p.name for p in merge):
            tell('Folders with "(old)" in the name are earlier results that were replaced. '
                 "They are left out of the merge - you can delete them.")
            merge = [p for p in merge if "(old" not in p.name]
        if merge:
            text, lib = app_merge(merge, status_file)
            results.append(text)
            open_path = lib or open_path
    if two:
        _finish_as_runner(results, open_path, status_file)
        return
    final = "FINISHED\n" + "\n\n".join(results)
    if open_path:
        final += f"\nOPEN {open_path}"
    _set_status(status_file, final)

# ----------------------------------------------------------------------------- keywords afterwards
KW_DONE = "_keywords_done.txt"


def add_missing_keywords(lib=None):
    """Write the animal keywords into library photos that were sorted without them (e.g. when
    ExifTool was missing). The animal comes from the folder the photo is in now, so photos moved
    in the library window get the right name. Remembers what is done; safe to run again."""
    cmd = find_exiftool()
    lib = Path(lib or _load_settings().get("library") or "")
    if not cmd or not lib.is_dir():
        print("No ExifTool or no library - nothing done.")
        return
    by_folder = {}
    for lab in load_labels(HERE / "species.csv"):
        if lab.is_animal:
            by_folder[(safe_name(lab.group), lab.folder)] = lab
            by_folder.setdefault(("_Check me", lab.folder), lab)
    done_file = lib / KW_DONE
    try:
        done = set(done_file.read_text(encoding="utf-8").splitlines())
    except OSError:
        done = set()
    exif = ExifTool(cmd)
    n = 0
    with open(done_file, "a", encoding="utf-8") as log:
        for root, dirs, files in os.walk(lib):
            rel = Path(root).relative_to(lib).parts
            dirs[:] = [d for d in dirs if not d.startswith(".") and not (rel == () and d == "_No animal")]
            if len(rel) != 2:
                continue
            lab = by_folder.get((rel[0], rel[1]))
            if lab is None:
                continue
            kws = lab.keywords() + (["CHECK ID"] if rel[0] == "_Check me" else [])
            for name in sorted(files):
                fp = Path(root) / name
                if fp.suffix.lower() not in PHOTO_EXTS | RAW_EXTS:
                    continue
                key = str(fp.relative_to(lib))
                if key in done:
                    continue
                try:
                    exif.add_keywords(fp, kws)
                except Exception as e:
                    print(f"  keywords failed for {name}: {e}")
                    continue
                log.write(key + "\n")
                n += 1
                if n % 200 == 0:
                    log.flush()
                    print(f"{n} photos got their keywords", flush=True)
    exif.close()
    print(f"Done: {n} photos got their keywords.")


def _start_keywords_in_background():
    """Once ExifTool is there, give the photos sorted without it their keywords (in the background)."""
    if not find_exiftool():
        return
    try:
        import fcntl
        fh = open(HERE / "_keywords.lock", "a")
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)      # already running? then leave it
        fh.close()
    except OSError:
        return
    out = open(HERE / "_keywords_output.txt", "a")
    subprocess.Popen(["nice", "-n", "15", sys.executable, str(Path(__file__).resolve()), "--add-keywords"],
                     cwd=str(HERE), stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                     start_new_session=True)


def app2_entry(status_file, folders):
    """The app (v3) is free again at once; this program asks the questions, shows the last window,
    and takes folders dropped meanwhile."""
    try:
        _start_keywords_in_background()
    except Exception:
        pass
    try:
        app_main(folders, status_file, two=True)
    except KeyboardInterrupt:
        if _RUNNER.get("fh"):
            _set_status(status_file, "FINISHED\nStopped. Nothing is lost - drop the folders again to carry on.")
    except Exception as e:
        if _RUNNER.get("fh"):
            _set_status(status_file, f"FINISHED\nSomething went wrong: {type(e).__name__}: {e}")
        traceback.print_exc()
    if _RUNNER.get("fh"):
        _stop_being_runner()
    if _RUNNER.get("ran"):
        show_finished(status_file, str(HERE / "_program_output.txt"))


# ----------------------------------------------------------------------------- learn from my photos
# The AI compares a photo with Willie's own sorted photos ("fingerprints" of up to 40 photos per
# animal). When the photos that look most like it are nearly all one animal, that answer counts -
# even when the general AI was not sure (three animals at a waterhole, Gemsbok or Roan...).
MY_PHOTOS_FILE = HERE / "cache" / "my_photos.npz"
MY_PHOTOS_PER_ANIMAL = 40
MY_PHOTOS_K = 10


class MyPhotos:
    def __init__(self):
        self.rel, self.label, self.srcdir, self.mtime, self.size, self.zs = [], [], [], [], [], []
        self.vecs = None
        self.lib = ""
        self.share_needed = 0.80        # set by calibrate()
        self.precision = 0.0
        self.tested = 0
        self.min_sim = 0.0              # the closest photo must look at least this much alike

    # ---------------------------------------------------------------- saving
    @classmethod
    def load(cls, lib=None):
        import numpy as np
        b = cls()
        try:
            d = np.load(MY_PHOTOS_FILE, allow_pickle=False)
            meta = json.loads(str(d["meta"]))
        except Exception:
            return None
        if lib and str(Path(lib).resolve()) != meta.get("lib"):
            # the library moved to another disc: the photos inside are the same (relative paths)
            pass
        b.lib = meta.get("lib", "")
        b.share_needed = float(meta.get("share_needed", 0.80))
        b.precision = float(meta.get("precision", 0))
        b.tested = int(meta.get("tested", 0))
        b.min_sim = float(meta.get("min_sim", 0.0))
        b.rel = [str(x) for x in d["rel"]]
        b.label = [str(x) for x in d["label"]]
        b.srcdir = [str(x) for x in d["srcdir"]]
        b.mtime = [float(x) for x in d["mtime"]]
        b.size = [int(x) for x in d["size"]]
        b.zs = [str(x) for x in d["zs"]]
        b.vecs = d["vecs"].astype("float32")
        return b if len(b.rel) else None

    def save(self):
        import numpy as np
        MY_PHOTOS_FILE.parent.mkdir(parents=True, exist_ok=True)
        meta = {"lib": self.lib, "share_needed": self.share_needed, "precision": self.precision,
                "tested": self.tested, "n": len(self.rel),
                "min_sim": self.min_sim}
        tmp = MY_PHOTOS_FILE.with_name("my_photos.tmp.npz")
        np.savez(tmp, rel=np.array(self.rel, dtype=str), label=np.array(self.label, dtype=str),
                 srcdir=np.array(self.srcdir, dtype=str), mtime=np.array(self.mtime, dtype="float64"),
                 size=np.array(self.size, dtype="int64"), zs=np.array(self.zs, dtype=str),
                 vecs=(self.vecs if self.vecs is not None else np.zeros((0, 1))).astype("float16"),
                 meta=np.array(json.dumps(meta)))
        os.replace(tmp, MY_PHOTOS_FILE)

    # ---------------------------------------------------------------- looking up
    def vote(self, vec, exclude=None):
        """-> (best animal, its share of the votes 0..1, similarity of the closest photo)"""
        import numpy as np
        if self.vecs is None or not len(self.rel) or vec is None:
            return None, 0.0, 0.0
        sims = self.vecs @ np.asarray(vec, dtype="float32")
        if exclude is not None:
            sims = np.where(exclude, -2.0, sims)
        k = min(MY_PHOTOS_K, len(sims))
        top = np.argpartition(-sims, k - 1)[:k]
        top = top[np.argsort(-sims[top])]
        best_sim = float(sims[top[0]])
        if best_sim <= -1.5:
            return None, 0.0, 0.0
        votes = {}
        for i in top:
            if sims[i] <= -1.5:
                continue
            w = float(np.exp(20.0 * (sims[i] - best_sim)))      # the closest photos count most
            votes[self.label[i]] = votes.get(self.label[i], 0.0) + w
        best = max(votes, key=votes.get)
        return best, votes[best] / sum(votes.values()), best_sim

    def agrees(self, vec, ai_top_names):
        """The animal 'my photos' are sure about, or None. ai_top_names: the general AI's best 5
        animals - the answer must be one of them (unless my photos are very sure)."""
        best, share, sim = self.vote(vec)
        if best is None or sim < self.min_sim:     # nothing in my photos looks really like it
            return None
        if share >= self.share_needed and (best in ai_top_names or share >= max(0.95, self.share_needed)):
            return best
        return None

    def correct(self, vec, name, ai_top_names):
        """The general AI is sure it is `name`, but my photos are very sure it is another animal
        that the AI also had in its best 5 (Gemsbok / Roan...): -> that animal, else None."""
        best, share, sim = self.vote(vec)
        if best is not None and best != name and best in ai_top_names and name in self.label \
                and sim >= self.min_sim and share >= max(0.90, self.share_needed):
            return best
        return None

    def strongly_other(self, vec, name):
        """True when my photos are very sure it is ANOTHER animal than `name`."""
        best, share, sim = self.vote(vec)
        # only when my photos know `name` too: otherwise they cannot judge it (an animal I have
        # not sorted yet would look most like some other animal that I did sort)
        return (best is not None and best != name and name in self.label and sim >= self.min_sim
                and share >= max(0.90, self.share_needed))

    # ---------------------------------------------------------------- self-test
    def calibrate(self):
        """Test on my own photos: for each one, ask the others (leaving out photos of the same
        burst). Choose how sure 'my photos' must be so that at least 98 of 100 answers are right."""
        import numpy as np
        n = len(self.rel)
        if n < 30:
            self.share_needed, self.precision, self.tested = 1.01, 0.0, n    # too few: not used
            return
        rng = np.random.default_rng(1)
        idx = rng.choice(n, size=min(n, 3000), replace=False)
        srcdir = np.array(self.srcdir)
        mtime = np.array(self.mtime)
        answers, sims_right = [], []
        for i in idx:
            same_burst = (srcdir == srcdir[i]) & (np.abs(mtime - mtime[i]) < 300)
            best, share, sim = self.vote(self.vecs[i], exclude=same_burst)
            if best is None:
                continue
            in_ai = best in self.zs[i].split("|")
            answers.append((share, in_ai, best == self.label[i]))
            if best == self.label[i]:
                sims_right.append(sim)
        self.share_needed, self.precision = 1.01, 0.0
        for need in [x / 100 for x in range(60, 100)]:
            took = [ok for sh, in_ai, ok in answers if sh >= need and (in_ai or sh >= max(0.95, need))]
            if len(took) >= 20 and sum(took) / len(took) >= 0.98:
                self.share_needed, self.precision = need, sum(took) / len(took)
                break
        self.tested = len(answers)
        # 9 of 10 right answers had a closest photo at least this alike
        self.min_sim = float(np.percentile(sims_right, 10)) if sims_right else 1.01
        if self.min_sim > 1:
            self.share_needed = 1.01


def _pick_examples(entries, per_animal):
    """Up to per_animal sorted photos of each animal, spread over the years and trips."""
    by = {}
    for e in entries:
        if e["kind"] == "sorted" and e["label"] is not None and e["label"].is_animal:
            by.setdefault(e["label"].common, []).append(e)
    picked = []
    for name, es in by.items():
        es.sort(key=lambda e: e["mtime"])
        if len(es) <= per_animal:
            picked += es
        else:
            step = len(es) / per_animal
            picked += [es[int(k * step)] for k in range(per_animal)]
    return picked


def learn_my_photos(photos, clf, detector, say=None, stop_after=None):
    """Bring the fingerprints of my photos up to date (only new or changed photos are looked at)
    and test how far they can be trusted. Returns the MyPhotos (or None)."""
    import numpy as np
    lib = photos.lib
    old = MyPhotos.load() or MyPhotos()
    have = {r: i for i, r in enumerate(old.rel)}
    picked = _pick_examples(photos.entries, MY_PHOTOS_PER_ANIMAL)
    animal_names = {l.common for l in clf.labels if l.is_animal}
    b = MyPhotos()
    b.lib = str(Path(lib).resolve())
    vecs, todo = [], []
    for e in picked:
        if e["label"].common not in animal_names:
            continue
        rel = str(e["path"].relative_to(lib))
        try:
            size = e["path"].stat().st_size
        except OSError:
            continue
        i = have.get(rel)
        if i is not None and old.size[i] == size and old.label[i] == e["label"].common:
            b.rel.append(rel); b.label.append(old.label[i]); b.srcdir.append(old.srcdir[i])
            b.mtime.append(old.mtime[i]); b.size.append(size); b.zs.append(old.zs[i])
            vecs.append(old.vecs[i])
        else:
            todo.append((e, rel, size))
    animal_idx = [i for i, l in enumerate(clf.labels) if l.is_animal]
    for n, (e, rel, size) in enumerate(todo, 1):
        if _stop_asked():
            break                             # what is learnt so far is kept
        if say:
            say(state="learning", done=n, total=len(todo))
        try:
            im = load_image(e["path"])
            boxes = []
            if detector:
                kind, boxes = decide(detector.detect(im))
            views = [(close_up(im, bx), conf) for _, conf, bx in boxes] or [(im, 1.0)]
            vec, p = clf.embed_views(views)
            pa = p[animal_idx]
            zs = "|".join(clf.labels[animal_idx[int(j)]].common for j in pa.topk(5).indices)
        except Exception as ex:
            print(f"  could not learn from {e['path'].name}: {ex}")
            continue
        src = e["log"].get("source") or str(e["path"])
        b.rel.append(rel); b.label.append(e["label"].common); b.srcdir.append(str(Path(src).parent))
        b.mtime.append(float(e["mtime"])); b.size.append(size); b.zs.append(zs)
        vecs.append(vec)
        if n % 200 == 0:                      # keep what is done, in case it is stopped
            b.vecs = np.stack(vecs).astype("float32")
            b.save()
        _gentle_pause()
        if stop_after and n >= stop_after:
            break
    if not vecs:
        return None
    b.vecs = np.stack(vecs).astype("float32")
    if say:
        say(state="testing", done=0, total=len(b.rel))
    b.calibrate()
    b.save()
    print(f"My photos: {len(b.rel)} examples of {len(set(b.label))} animals. Trusted at "
          f"{b.share_needed:.2f} of the votes, closest photo at least {b.min_sim:.2f} alike "
          f"({b.precision:.1%} right in the self-test of {b.tested}).")
    return b


# ----------------------------------------------------------------------------- Check me: look again
_PICTURE_SLOTS = threading.BoundedSemaphore(2)
RECHECK_STATUS = "_recheck_status.json"
RECHECK_STOP = "_recheck_stop"     # made by the Stop button: the run stops at the next photo


def _stop_asked():
    return (HERE / RECHECK_STOP).exists()


def recheck_check_me(lib=None, region="all", threshold=0.50):
    """Let the AI look again at the 'Check me' photos only. It looks harder than the first time:
    - the close-ups AND the whole photo,
    - also 'no animal' things (a bridge, rocks, a building, a landscape...),
    - photos taken one after the other (a burst of the same animal) help each other.
    Photos it is now sure about go into their animal folder (or No animal); the rest stay."""
    lib = Path(lib or _load_settings().get("library") or "")
    status_path = HERE / RECHECK_STATUS

    def say(**kw):
        try:
            tmp = status_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(kw))
            os.replace(tmp, status_path)
        except OSError:
            pass

    say(state="reading", done=0, total=0)
    photos = PhotoLibrary(lib)
    photos.scan()
    items = [e for e in photos.entries if e["kind"] == "check"]
    total = len(items)
    say(state="loading", done=0, total=total)
    labels = load_labels(HERE / "species.csv", region)
    clf = Classifier("bioclip-2", labels, HERE / "cache")
    try:
        detector = AnimalDetector(HERE / "cache", clf.device)
    except Exception as ex:
        print(f"MegaDetector not available: {ex}")
        detector = None
    animal = [l.is_animal for l in labels]

    # 0. learn from my own sorted photos (only new ones are looked at, after the first time)
    try:
        mine = learn_my_photos(photos, clf, detector, say=say)
    except Exception as ex:
        traceback.print_exc()
        print(f"could not learn from my photos: {ex}")
        mine = None
    say(state="looking", done=0, total=total)

    # 1. look at every photo
    seen = []                       # (entry, all-label probabilities, megadetector kind)
    fingerprints = {}               # entry id -> fingerprint (compared with my photos)
    for n, e in enumerate(items, 1):
        if _stop_asked():
            break
        try:
            im = load_image(e["path"])
            kind, boxes = decide(detector.detect(im)) if detector else ("animal", [])
            closeups = [(close_up(im, bx), conf) for _, conf, bx in boxes]
            views = closeups + [(im, 0.5)]
            pr = clf.probs_all(views, whole_last=True)
            if kind == "animal" and boxes and max(c for _, c, _ in boxes) < 0.5:
                pw = clf.probs_all([(im, 1.0)])         # detector only half sure: the whole photo
                if float(pw.masked_fill(clf.torch.tensor(animal), 0).sum()) >= 0.5:
                    pr = pw                             # it is a landscape, not an aardwolf
            seen.append((e, pr, kind))
            if mine is not None:
                fingerprints[e["id"]] = clf.embed_views(closeups or [(im, 1.0)])[0]
        except Exception as ex:
            print(f"  could not look at {e['path'].name}: {ex}")
        say(state="looking", done=n, total=total)
        _gentle_pause()

    # 2. photos of one burst (same original folder, taken within 90 seconds) help each other
    def folder_of(e):
        return str(Path(e["log"].get("source") or e["path"]).parent)
    seen.sort(key=lambda x: (folder_of(x[0]), x[0]["mtime"]))
    bursts, cur = [], []
    for x in seen:
        if cur and (folder_of(x[0]) != folder_of(cur[-1][0]) or x[0]["mtime"] - cur[-1][0]["mtime"] > 90):
            bursts.append(cur)
            cur = []
        cur.append(x)
    if cur:
        bursts.append(cur)

    import torch
    amask = torch.tensor(animal)
    moved_animal, moved_none, stayed, kinds_moved = 0, 0, 0, {}
    by_mine, held_back = 0, 0
    handled = 0
    say(state="moving", done=0, total=len(seen))
    for burst in bursts:
        if _stop_asked():
            break
        handled += len(burst)
        say(state="moving", done=handled, total=len(seen), moved=moved_animal + moved_none)
        animal_p = []
        for e, p, kind in burst:
            a = p.masked_fill(~amask, 0)
            animal_p.append(a / max(float(a.sum()), 1e-9))
        mean = torch.stack(animal_p).mean(0)
        tops = [int(a.argmax()) for a in animal_p]
        nothings = [float(p.masked_fill(amask, 0).sum()) for _, p, _ in burst]
        agree = (len(burst) >= 3 and len(set(tops)) == 1 and float(mean[tops[0]]) >= 0.40
                 and max(nothings) < 0.30)    # not for a burst of flowers that all look like one bird
        for (e, p, kind), a in zip(burst, animal_p):
            nothing = float(p.masked_fill(amask, 0).sum())          # 'no animal' things
            combined = a if len(burst) == 1 else 0.3 * a + 0.7 * mean
            vals, idx = combined.topk(2)
            ctop = [(int(i), float(v)) for i, v in zip(idx, vals)]
            best, best_p = ctop[0]
            gmass = {}
            for li, lab in enumerate(labels):
                if lab.is_animal:
                    gmass[lab.group] = gmass.get(lab.group, 0.0) + float(combined[li])
            sure = sure_enough(ctop, labels, threshold, gmass)
            if agree and best == tops[0]:      # 3 or more photos of one burst all say the same animal
                sure = True
            best_raw = float(p.masked_fill(~amask, 0).max())        # the best animal, before burst help
            if nothing >= 0.5 or nothing > best_raw or (kind != "animal" and nothing >= 0.3):
                no_lab = labels[int(p.masked_fill(amask, 0).argmax())].common
                sub = kind if kind in ("People", "Vehicles") else no_lab
                ok, _ = photos.move(e["id"], "noanimal", by_ai=True, no_animal_sub=sub)
                moved_none += ok
            elif nothing >= 0.30:
                stayed += 1                    # could be a flower, a bridge...: let a person decide
            else:
                fp = fingerprints.get(e["id"])
                name = labels[best].common
                ai_top = [labels[int(i)].common for i in combined.topk(5).indices]
                if sure and mine is not None and mine.strongly_other(fp, name):
                    target = mine.correct(fp, name, ai_top)    # my photos say clearly: another animal
                    if target:
                        by_mine += 1
                    else:
                        held_back += 1
                elif sure:
                    target = name
                else:
                    target = mine.agrees(fp, ai_top) if mine is not None else None
                    if target:
                        by_mine += 1
                if target and target in photos.by_common:
                    ok, _ = photos.move(e["id"], target, by_ai=True)
                    if ok:
                        moved_animal += 1
                        kinds_moved[target] = kinds_moved.get(target, 0) + 1
                else:
                    stayed += 1
    top = sorted(kinds_moved.items(), key=lambda kv: -kv[1])[:8]
    stopped = _stop_asked()
    if stopped:
        stayed = total - moved_animal - moved_none
    try:
        (HERE / RECHECK_STOP).unlink()
    except OSError:
        pass
    summary = (("Stopped, as you asked. Nothing is lost - the rest stay in Check me.\n\n" if stopped else "")
               + f"The AI looked again at {len(seen) if stopped else total} Check me photos.\n"
               f"{moved_animal} went into their animal folder"
               + (" (" + ", ".join(f"{k} {v}" for k, v in top) + ")" if top else "") + ".\n"
               f"{moved_none} had no animal (bridge, rocks, landscape...) and went to No animal.\n"
               f"{stayed} stay in Check me for you to look at."
               + (f"\n\nLearning from your own sorted photos decided {by_mine} of them"
                  + (f", and held back {held_back} where your photos clearly showed another animal"
                     if held_back else "") + "." if mine is not None else ""))
    print(summary)
    say(state="done", done=total, total=total, summary=summary)
    if photos.exif:
        photos.exif.close()


def start_recheck_in_background():
    try:
        (HERE / RECHECK_STOP).unlink()
    except OSError:
        pass
    try:
        import fcntl
        fh = open(HERE / "_recheck.lock", "a")
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fh.close()
    except OSError:
        return False                    # already busy
    try:
        (HERE / RECHECK_STATUS).write_text(json.dumps({"state": "starting", "done": 0, "total": 0}))
    except OSError:
        pass
    out = open(HERE / "_recheck_output.txt", "w")
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--recheck"], cwd=str(HERE),
                     stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
    return True


# ============================================================================= focus
# The Focus tab: is the animal in the photo sharp? MegaDetector finds the animal; only that part
# of the photo is measured (a blurred background is fine - a blurred animal is not). See _focus_raw.
FOCUS_SCORES = "_focus_scores2.csv"         # in the library: remembered scores (version 2 of the measure)
FOCUS_FIELDS = ["copy", "mtime", "score", "how", "box"]
FOCUS_JOB = "_focus_job.json"
FOCUS_STATUS = "_focus_status.json"
FOCUS_STOP = "_focus_stop"
FOCUS_LOCK = "_focus.lock"
BEST_JOB = "_best_job.json"
BEST_MARK = ".wildlife-sorter-best"


def _focus_raw(gray, cap=1000):
    """gray: PIL 'L' image of the animal (from a ~3000 px photo) -> about 0.45 (blurry) to 0.85 (sharp).
    How much fine detail disappears when the picture is blurred on purpose: a sharp picture loses a
    lot, a blurry one hardly changes - whatever the brightness or contrast.
    Version 2 (12 Dec): tested on 39 of Willie's lions + 30 kingfishers. A median filter first takes
    away grain (night photos looked 'sharp'); a big animal is made at most 1000 px (version 1 made
    every animal 420 px: a lion filling the photo became 5x smaller and every lion looked sharp)."""
    import numpy as np
    from PIL import Image, ImageFilter
    c = gray.filter(ImageFilter.MedianFilter(3))
    s = cap / max(c.size)
    if s < 1:
        c = c.resize((max(8, round(c.width * s)), max(8, round(c.height * s))), Image.BOX)
    a = np.asarray(c, dtype=np.float32)
    n = 9
    parts = []
    for axis in (0, 1):
        L = a.shape[axis]
        if L <= n + 2:
            return 0.0
        cs = np.cumsum(a, axis=axis, dtype=np.float32)
        cs = np.concatenate([np.zeros_like(cs.take([0], axis=axis)), cs], axis=axis)
        b = (cs.take(range(n, L + 1), axis=axis) - cs.take(range(0, L + 1 - n), axis=axis)) / n
        a2 = a.take(range(n // 2, n // 2 + b.shape[axis]), axis=axis)
        d = np.abs(np.diff(a2, axis=axis))
        v = np.maximum(0, d - np.abs(np.diff(b, axis=axis)))
        parts.append((d, v))
    H = min(parts[0][0].shape[0], parts[1][0].shape[0])
    W = min(parts[0][0].shape[1], parts[1][0].shape[1])
    t = min(48, H, W)
    ny, nx = max(1, H // t), max(1, W // t)

    def tiles(x):
        return x[:ny * t, :nx * t].reshape(ny, t, nx, t).sum(axis=(1, 3))
    (dV, vV), (dH, vH) = [(tiles(d[:H, :W]), tiles(v[:H, :W])) for d, v in parts]
    sharp = np.minimum(vV / (dV + 1e-3), vH / (dH + 1e-3)).ravel()   # both ways: movement blur counts
    edge = ((dV + dH) / (t * t)).ravel()
    ok = edge >= max(2.0, 0.35 * edge.max())                # only the parts with detail (eye, mane, fur)
    vals = np.sort(sharp[ok])[::-1]
    return float(vals[:3].mean()) if len(vals) else 0.0


def focus_percent(raw):
    return int(round(min(1.0, max(0.0, (raw - 0.45) / 0.40)) * 100))


def measure_focus(path, detector):
    """-> (score 0-100, how, box) - how: 'animal', 'person' or 'whole' (no animal found: less exact);
    box: the part measured as 'x;y;w;h' (fractions of the photo), '' for the whole photo."""
    from PIL import Image, ImageOps
    path = Path(path)
    big = None
    if path.suffix.lower() in {".jpg", ".jpeg"}:
        try:
            big = Image.open(path)
            big.draft("L", (3000, 3000))
            big = ImageOps.exif_transpose(big).convert("L")
        except Exception:
            big = None
    small = load_image(path)
    if big is None:
        big = small.convert("L")
    box, how = None, "whole"
    if detector is not None:
        dets = detector.detect(small)
        for kind, minimum in (("animal", 0.2), ("person", 0.3)):
            found = sorted([d for d in dets if d[0] == kind and d[1] >= minimum], key=lambda d: -d[1])
            if found:
                box, how = found[0][2], kind
                break
    W, H = big.size
    if box:
        x, y, w, h = box
        part = big.crop((int(max(0, x * W)), int(max(0, y * H)),
                         int(min(W, (x + w) * W)), int(min(H, (y + h) * H))))
        if min(part.size) >= 24:
            return focus_percent(_focus_raw(part)), how, ";".join(f"{v:.4f}" for v in box)
    return focus_percent(_focus_raw(big, 1000)), "whole", ""


def read_focus_scores(lib):
    """-> {relative path: (mtime, score, how)}"""
    out = {}
    p = Path(lib) / FOCUS_SCORES
    if p.exists():
        try:
            with open(p, newline="", encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    try:
                        out[nfc(r["copy"])] = (float(r["mtime"]), int(r["score"]), r.get("how") or "",
                                               r.get("box") or "")
                    except (KeyError, ValueError):
                        pass
        except OSError:
            pass
    return out


def _focus_key(lib, path):
    try:
        return nfc(str(Path(path).relative_to(lib)))
    except ValueError:
        return nfc(str(path))


def focus_job():
    """Background run (--focus): measure the photos listed in _focus_job.json."""
    status = HERE / FOCUS_STATUS

    def say(**kw):
        try:
            tmp = status.with_suffix(".tmp")
            tmp.write_text(json.dumps(kw))
            os.replace(tmp, status)
        except OSError:
            pass
    job = json.loads((HERE / FOCUS_JOB).read_text())
    lib = Path(job["lib"])
    paths = [Path(p) for p in job["paths"]]
    total = len(paths)
    say(state="loading", done=0, total=total)
    device = "cpu"
    try:
        import torch
        device = "mps" if torch.backends.mps.is_available() else ("cuda" if torch.cuda.is_available() else "cpu")
    except Exception:
        pass
    try:
        detector = AnimalDetector(HERE / "cache", device)
    except Exception as ex:
        print(f"MegaDetector not available: {ex}")
        detector = None
    scores = lib / FOCUS_SCORES
    new_file = not scores.exists()
    done = 0
    with open(scores, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FOCUS_FIELDS)
        if new_file:
            w.writeheader()
        for p in paths:
            if (HERE / FOCUS_STOP).exists():
                break
            say(state="measuring", done=done, total=total)
            try:
                mtime = p.stat().st_mtime
                score, how, box = measure_focus(p, detector)
                w.writerow({"copy": _focus_key(lib, p), "mtime": f"{mtime:.0f}", "score": score, "how": how,
                            "box": box})
                f.flush()
            except Exception as ex:
                print(f"could not measure {p.name}: {ex}")
            done += 1
    stopped = (HERE / FOCUS_STOP).exists()
    say(state="done", done=done, total=total, stopped=stopped)


def start_focus_in_background(lib, paths):
    """-> 'started', 'busy' (already measuring) or 'nothing' (all measured before)."""
    if not paths:
        return "nothing"
    try:
        (HERE / FOCUS_STOP).unlink()
    except OSError:
        pass
    if _lock_held(FOCUS_LOCK):
        return "busy"
    (HERE / FOCUS_JOB).write_text(json.dumps({"lib": str(lib), "paths": [str(p) for p in paths]}))
    (HERE / FOCUS_STATUS).write_text(json.dumps({"state": "starting", "done": 0, "total": len(paths)}))
    out = open(HERE / "_focus_output.txt", "w")
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--focus"], cwd=str(HERE),
                     stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
    return "started"


# ============================================================================= library window
# "Wildlife Library" window: opens in the web browser (nothing is sent anywhere - it runs on
# this Mac only). Check the "Check me" photos, find photos, see the species list.
VIEWER_PORT = 8765
VIEWER_VERSION = "31"
PRIMARY_ORDER = [".jpg", ".jpeg", ".heic", ".heif", ".png", ".tif", ".tiff"]
BROWSER_EXTS = {".jpg", ".jpeg", ".png"}


class PhotoLibrary:
    def __init__(self, lib):
        self.lib = Path(lib)
        self.labels = [l for l in load_labels(HERE / "species.csv") if l.is_animal]
        self.by_common = {l.common: l for l in self.labels}
        self.by_folder = {}
        for l in self.labels:
            self.by_folder[nfc(l.folder)] = l
            self.by_folder[nfc(safe_name(l.common))] = l
        self.entries, self.ready, self.scanned = [], False, 0
        self.lock = threading.RLock()
        self.exif = None
        cmd = find_exiftool()
        if cmd:
            try:
                self.exif = ExifTool(cmd)
            except Exception:
                self.exif = None

    # ------------------------------------------------------------------ reading the library
    def _label_for_folder(self, group_dir, name):
        lab = self.by_folder.get(nfc(name))
        if lab is None:          # a folder the species list does not know (made by hand?)
            lab = Label(group_dir, name, "")
            self.by_folder[nfc(name)] = lab
        return lab

    def _read_log(self):
        info = {}
        log = self.lib / LOG_NAME
        if log.exists():
            try:
                with open(log, newline="", encoding="utf-8") as f:
                    for r in csv.DictReader(f):
                        if r.get("copy"):
                            info[nfc(r["copy"])] = r
            except Exception:
                pass
        corr = self.lib / CORRECTIONS_NAME            # moves made earlier in this window
        if corr.exists():
            try:
                with open(corr, newline="", encoding="utf-8") as f:
                    for r in csv.DictReader(f):
                        old = info.pop(nfc(r["old_copy"]), None)
                        if old is not None and r.get("new_copy"):
                            info[nfc(r["new_copy"])] = old
            except Exception:
                pass
        return info

    def scan(self):
        with self.lock:
            self.ready, self.scanned = False, 0
        if not sort_is_busy():
            try:
                with self.lock:
                    tidy_library(self.lib)
            except Exception as ex:
                print(f"could not tidy the library: {ex}")
        log = self._read_log()
        entries = []

        def add_folder(folder, kind, label, sub=""):
            try:
                files = [f for f in folder.iterdir() if f.is_file() and not f.name.startswith(".")]
            except OSError:
                return
            stems = {}
            for f in files:
                ext = f.suffix.lower()
                if ext in PHOTO_EXTS or ext in RAW_EXTS:
                    stems.setdefault(f.stem.lower(), []).append(f)
            for group in stems.values():
                group.sort(key=lambda f: (PRIMARY_ORDER.index(f.suffix.lower())
                                          if f.suffix.lower() in PRIMARY_ORDER else 99, f.name))
                main_f = group[0]
                try:
                    mtime = main_f.stat().st_mtime
                except OSError:
                    mtime = 0
                row = log.get(nfc(main_f)) or {}
                src = row.get("source") or ""
                # the year: from the original folder name ("2012 SPOOKVOEL EN SLANG"), else the file date
                year = ""
                for part in reversed(Path(src).parent.parts if src else ()):
                    m = re.search(r"(?<!\d)(19[89]\d|20[0-4]\d)(?!\d)", part)
                    if m:
                        year = int(m.group(1))
                        break
                if not year and mtime:
                    year = time.localtime(mtime).tm_year
                entries.append({"path": main_f, "companions": group[1:], "kind": kind, "label": label,
                                "sub": sub, "mtime": mtime, "year": year,
                                "source_folder": Path(src).parent.name if src else "",
                                "log": row})
            self.scanned = len(entries)

        for top in sorted(self.lib.iterdir()):
            if not top.is_dir() or top.name.startswith("."):
                continue
            if top.name == "_Check me":
                for d in sorted(top.iterdir()):
                    if d.is_dir():
                        add_folder(d, "check", self._label_for_folder("_Check me", d.name))
            elif top.name == "_No animal":
                for root, dirs, _files in os.walk(top):
                    dirs[:] = sorted(x for x in dirs if not x.startswith("."))
                    add_folder(Path(root), "noanimal", None,
                               "No animal" if Path(root) == top else Path(root).name)
            elif top.name.startswith("_"):
                continue
            else:
                for d in sorted(top.iterdir()):
                    if d.is_dir() and not d.name.startswith("."):
                        add_folder(d, "sorted", self._label_for_folder(top.name, d.name))
        for i, e in enumerate(entries):
            e["id"] = i
            e["text"] = None
        with self.lock:
            self.entries = entries
            self.ready = True
        self.apply_keyword_fixes()

    def apply_keyword_fixes(self):
        """_keyword_fixes.csv (path, remove, add - keywords separated by ;): keyword changes noted
        for photos that were moved without ExifTool at hand (e.g. by Claude). Done once, here."""
        fixes = self.lib / KEYWORD_FIXES
        if not self.exif or not fixes.exists():
            return
        try:
            done = fixes.with_name(KEYWORD_FIXES + ".applying")
            os.replace(fixes, done)
            with open(done, newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            for r in rows:
                path = Path(r.get("path") or "")
                if not path.is_absolute():
                    path = self.lib / path
                if path.exists():
                    try:
                        self.exif.change_keywords(path, [k for k in (r.get("remove") or "").split(";") if k],
                                                  [k for k in (r.get("add") or "").split(";") if k])
                    except Exception as ex:
                        print(f"keywords failed for {path.name}: {ex}")
            os.replace(done, fixes.with_name(KEYWORD_FIXES + ".done"))
            print(f"Keywords changed for {len(rows)} photos.")
        except Exception as ex:
            print(f"could not change keywords: {ex}")

    # ------------------------------------------------------------------ answers for the page
    def label_json(self, l):
        return {"en": l.common, "af": l.afrikaans if l.afrikaans.lower() != l.common.lower() else "",
                "group": l.group, "sci": l.scientific}

    def entry_json(self, e):
        l = e["label"]
        return {"id": e["id"], "name": e["path"].name, "kind": e["kind"], "year": e["year"],
                "en": l.common if l else e["sub"], "af": (l.afrikaans if l and
                                                         l.afrikaans.lower() != l.common.lower() else ""),
                "group": l.group if l else "_No animal", "folder": e["source_folder"],
                "raw": [c.suffix.upper().lstrip(".") for c in e["companions"]]}

    def _text(self, e):
        if e["text"] is None:
            l = e["label"]
            bits = [e["path"].name, e["source_folder"], str(e["year"]), e["sub"]]
            if l:
                bits += [l.common, l.afrikaans, l.scientific, l.group]
            if e["kind"] == "check":
                bits.append("check me")
            if e["kind"] == "noanimal":
                bits.append("no animal")
            e["text"] = plain(" ".join(b for b in bits if b))
        return e["text"]

    def search(self, q="", species="", offset=0, limit=120, sub="", year=""):
        """species '*': all sorted animal photos. year: only that year."""
        limit = max(1, min(int(limit), 200000))
        words = plain(q).split()
        with self.lock:
            hits = []
            for e in self.entries:
                if e.get("gone"):
                    continue
                if sub:
                    if e["kind"] == "noanimal" and e["sub"] == sub:
                        hits.append(e)
                    continue
                if year and str(e["year"]) != str(year):
                    continue
                if species:
                    if not e["label"] or e["kind"] != "sorted" or (species != "*" and e["label"].common != species):
                        continue
                if words:
                    t = self._text(e)
                    if not all(w in t for w in words):
                        continue
                elif not species:
                    continue
                hits.append(e)
        hits.sort(key=lambda e: (e["year"] or 0, e["mtime"], e["path"].name))
        return {"total": len(hits), "items": [self.entry_json(e) for e in hits[offset:offset + limit]]}

    def check_list(self):
        with self.lock:
            items = [e for e in self.entries if e["kind"] == "check" and not e.get("gone")]
        items.sort(key=lambda e: (e["label"].common if e["label"] else "", e["mtime"]))
        out = []
        for e in items:
            j = self.entry_json(e)
            guesses = []
            row = e["log"]
            if e["label"]:
                guesses.append((e["label"].common, row.get("confidence") or ""))
            for k in ("second", "third"):
                g = row.get(f"{k}_guess") or ""
                if g and g in self.by_common and g not in [x[0] for x in guesses]:
                    guesses.append((g, row.get(f"{k}_confidence") or ""))
            j["guesses"] = [dict(self.label_json(self.by_common.get(g) or e["label"]),
                                 pct=(f"{float(c) * 100:.0f}%" if c else "")) for g, c in guesses]
            out.append(j)
        return out

    def focus_scores(self, ids):
        """-> {id: [score, how]} for the photos measured before (and not changed since)."""
        p = self.lib / FOCUS_SCORES
        try:
            mt = p.stat().st_mtime
        except OSError:
            return {}
        if getattr(self, "_focus_mt", None) != mt:
            self._focus_cache, self._focus_mt = read_focus_scores(self.lib), mt
        out = {}
        for i in ids:
            e = self.get(int(i))
            if e is None:
                continue
            r = self._focus_cache.get(_focus_key(self.lib, e["path"]))
            if r and abs(r[0] - e["mtime"]) < 2:
                out[str(e["id"])] = [r[1], r[2], r[3]]
        return out

    def showcase(self, n=6):
        """Some of the sharpest photos for the main page: a different set each time, one per animal."""
        import random
        scores = read_focus_scores(self.lib) if (self.lib / FOCUS_SCORES).exists() else {}
        if not scores:
            return []
        per = {}
        with self.lock:
            for e in self.entries:
                if e.get("gone") or e["kind"] != "sorted" or not e["label"]:
                    continue
                r = scores.get(_focus_key(self.lib, e["path"]))
                if r and abs(r[0] - e["mtime"]) < 2 and r[1] >= 80 and r[2] == "animal":
                    per.setdefault(e["label"].common, []).append((r[1], e))
        animals = list(per)
        random.shuffle(animals)
        out, used = [], set()
        for a in animals[:n]:
            best = sorted(per[a], key=lambda t: -t[0])[:30]          # among the 30 sharpest of that animal
            e = random.choice(best)[1]
            out.append(self.entry_json(e))
            used.add(e["id"])
        pool = [e for v in per.values() for _, e in v if e["id"] not in used]
        random.shuffle(pool)
        for e in pool[:max(0, n - len(out))]:                     # few animals measured: more of each
            out.append(self.entry_json(e))
        return out

    def best_plan(self, n, blur):
        """-> (jobs [(file, place in the copy)], animals, photos, not measured): the n sharpest photos
        of every animal; never one under the 'blurry' line."""
        p = self.lib / FOCUS_SCORES
        scores = read_focus_scores(self.lib) if p.exists() else {}
        groups, missing = {}, 0
        with self.lock:
            for e in self.entries:
                if e.get("gone") or e["kind"] != "sorted" or not e["label"]:
                    continue
                r = scores.get(_focus_key(self.lib, e["path"]))
                if not r or abs(r[0] - e["mtime"]) >= 2:
                    missing += 1
                    continue
                if r[1] < blur:
                    continue
                groups.setdefault((e["label"].group, e["path"].parent.name), []).append((r[1], e))
        jobs, photos = [], 0
        for (group, folder), items in sorted(groups.items()):
            items.sort(key=lambda t: -t[0])
            for score, e in items[:n]:
                photos += 1
                for f in [e["path"]] + e["companions"]:
                    if f.exists():
                        jobs.append((str(f), str(Path(group) / folder / f.name)))
        return jobs, len(groups), photos, missing

    def focus_start(self, ids):
        known = self.focus_scores(ids)
        paths = []
        for i in ids:
            e = self.get(int(i))
            if e is not None and str(e["id"]) not in known:
                paths.append(e["path"])
        return start_focus_in_background(self.lib, paths), len(paths)

    def years_list(self):
        """Per top folder on the photo disc (2016, 2017, '2016 KGALAGADI-KRUGER'...): how many photos
        are in the library, and - counted in the background - how many are not sorted yet."""
        rows = {}
        log = self.lib / LOG_NAME
        if log.exists():
            with open(log, newline="", encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    src = r.get("source") or ""
                    top = _top_folder(src)
                    if not top:
                        continue
                    x = rows.setdefault(top, {"folder": top, "name": Path(top).name, "animals": 0,
                                              "noanimal": 0, "check": 0, "deleted": 0, "unreadable": 0})
                    st = r.get("status") or ""
                    if st in ("sorted", "checked") and r.get("group") != "_No animal":
                        x["animals"] += 1
                    elif st in ("no animal",) or (st == "checked" and r.get("group") == "_No animal"):
                        x["noanimal"] += 1
                    elif st == "check":
                        x["check"] += 1
                    elif st == "deleted":
                        x["deleted"] += 1
                    elif st == "unreadable":
                        x["unreadable"] += 1
        # Check me: count what is really in the Check me folder (the list does not always say so)
        for x in rows.values():
            x["animals"] += x["check"]
            x["check"] = 0
        with self.lock:
            for e in self.entries:
                if e["kind"] == "check" and not e.get("gone"):
                    top = _top_folder((e.get("log") or {}).get("source") or "")
                    if top in rows:
                        rows[top]["check"] += 1
                        if rows[top]["animals"]:
                            rows[top]["animals"] -= 1
        out = sorted(rows.values(), key=lambda x: x["name"])
        with self.lock:
            counted = dict(getattr(self, "_todo_counts", {}))
        for x in out:
            x["todo"] = counted.get(x["folder"])           # None = still counting / disc not there
            x["there"] = Path(x["folder"]).is_dir()
            x["count"] = x["folder"].startswith("/Volumes/")  # only photo discs are counted
        if not getattr(self, "_counting", False) and time.time() - getattr(self, "_counted_at", 0) > 300:
            self._counting = True
            self._counted_at = time.time()
            threading.Thread(target=self._count_years, args=([x["folder"] for x in out],),
                             daemon=True).start()
        return {"years": out}

    def _count_years(self, folders):
        try:
            for fo in folders:
                if fo.startswith("/Volumes/") and Path(fo).is_dir():
                    n = _count_todo(Path(fo), self.lib)
                    with self.lock:
                        if not hasattr(self, "_todo_counts"):
                            self._todo_counts = {}
                        self._todo_counts[fo] = n
        finally:
            self._counting = False

    def categories(self):
        """Willie's own categories (folders under _No animal), by name, so 'Grandchildren' and
        'Grandchildren - Anna', 'Grandchildren - Ben' sit together."""
        cats = list(DEFAULT_CATEGORIES)
        try:
            for ln in (self.lib / CATEGORIES_FILE).read_text(encoding="utf-8").splitlines():
                ln = ln.strip()
                if ln.startswith("-"):              # a standard one that was renamed
                    if ln[1:] in cats:
                        cats.remove(ln[1:])
                elif ln and ln not in cats:
                    cats.append(ln)
        except OSError:
            pass
        return sorted(cats, key=lambda c: (c != "People", c.lower()))

    def remove_category(self, name):
        """Remove a name ('Kleinkinders - Tivan'): its photos go back to 'Kleinkinders'.
        A main category can only be removed when it is empty (nothing is ever thrown away here)."""
        cats = self.categories()
        if name not in cats:
            return False, "That is not one of your categories."
        head, _, rest = name.partition(" - ")
        if rest and head in cats:
            ok, msg = self.rename_category(name, head)        # puts the photos together with 'head'
            return (ok, head) if ok else (False, msg)
        with self.lock:
            n = sum(1 for e in self.entries if e["kind"] == "noanimal" and e.get("sub") == name
                    and not e.get("gone"))
        if n or any(c.startswith(name + " - ") for c in cats):
            return False, (f'"{name}" still has photos or names in it. Move those photos to another '
                           "category first (tick them and choose where they must go), then remove it.")
        lines = []
        try:
            lines = [ln.strip() for ln in (self.lib / CATEGORIES_FILE).read_text(encoding="utf-8").splitlines()
                     if ln.strip() and ln.strip() != name]
        except OSError:
            pass
        if name in DEFAULT_CATEGORIES:
            lines.append("-" + name)
        (self.lib / CATEGORIES_FILE).write_text("\n".join(lines) + "\n", encoding="utf-8")
        try:
            (self.lib / "_No animal" / safe_name(name)).rmdir()
        except OSError:
            pass
        return True, ""

    def rename_category(self, old, new):
        """Rename one of Willie's categories: its folder (and 'Old - name' folders under it) and
        everything the lists remember about it. -> (ok, message)"""
        new = safe_name(new.strip())[:60]
        cats = self.categories()
        if old not in cats:
            return False, "That is not one of your categories."
        if not new or new == "Unknown":
            return False, "Please type a name."
        if new == old:
            return True, new
        if sort_is_busy() or _lock_held("_recheck.lock"):
            return False, "Wildlife Sorter is busy (sorting or looking again). Please rename when it has finished."
        base = self.lib / "_No animal"
        pairs = [(old, new)] + [(c, new + c[len(old):]) for c in cats if c.startswith(old + " - ")]
        moved = {}
        with self.lock:
            for a, b in pairs:
                src, dst = base / safe_name(a), base / safe_name(b)
                if src.is_dir():
                    if dst.exists():                 # the new name exists already: put them together
                        for f in list(src.iterdir()):
                            t, n = dst / f.name, 2
                            while t.exists():
                                t = dst / f"{f.stem} ({n}){f.suffix}"
                                n += 1
                            shutil.move(str(f), str(t))
                            _fix_paths(self.lib, f, t)
                            moved[f] = t
                        try:
                            src.rmdir()
                        except OSError:
                            pass
                    else:
                        os.rename(src, dst)
                        _fix_paths(self.lib, src, dst)
            lines = []
            try:
                lines = [ln.strip() for ln in (self.lib / CATEGORIES_FILE).read_text(encoding="utf-8").splitlines()
                         if ln.strip()]
            except OSError:
                pass
            for a, b in pairs:
                lines = [ln for ln in lines if ln != a]
                if a in DEFAULT_CATEGORIES:
                    lines.append("-" + a)
                if b not in lines and b not in DEFAULT_CATEGORIES:
                    lines.append(b)
            (self.lib / CATEGORIES_FILE).write_text("\n".join(lines) + "\n", encoding="utf-8")
            # the photos in memory: new folder (and new file name when two folders were put together)
            newname = dict(pairs)
            for e in self.entries:
                if e["kind"] == "noanimal" and e.get("sub") in newname:
                    b = newname[e["sub"]]
                    d = base / safe_name(b)
                    e["sub"] = b
                    e["path"] = moved.get(e["path"], d / e["path"].name)
                    e["companions"] = [moved.get(c, d / c.name) for c in e["companions"]]
                    e["text"] = None
        return True, new

    def add_category(self, name):
        name = safe_name(name.strip())[:60]
        if not name or name == "Unknown":
            return False, "Please type a name."
        if name.lower() in (c.lower() for c in self.categories()):
            return True, name
        with open(self.lib / CATEGORIES_FILE, "a", encoding="utf-8") as f:
            f.write(name + "\n")
        return True, name

    def species_list(self):
        stats = {}
        with self.lock:
            for e in self.entries:
                if e["kind"] != "sorted" or not e["label"] or e.get("gone"):
                    continue
                s = stats.setdefault(e["label"].common, {"n": 0, "first": None, "last": None})
                s["n"] += 1
                y = e["year"]
                if y:
                    s["first"] = y if s["first"] is None else min(s["first"], y)
                    s["last"] = y if s["last"] is None else max(s["last"], y)
            known = {l.common: l for l in self.by_folder.values()}
        rows = []
        for name, s in stats.items():
            l = known.get(name)
            rows.append(dict(self.label_json(l), n=s["n"], first=s["first"], last=s["last"]))
        n_check = sum(1 for e in self.entries if e["kind"] == "check" and not e.get("gone"))
        n_none = sum(1 for e in self.entries if e["kind"] == "noanimal" and not e.get("gone"))
        others = {}
        for e in self.entries:
            if e["kind"] == "noanimal" and not e.get("gone"):
                others[e["sub"]] = others.get(e["sub"], 0) + 1
        for c in self.categories():
            others.setdefault(c, 0)
        return {"species": rows, "check": n_check, "noanimal": n_none, "others": others,
                "photos": sum(s["n"] for s in stats.values())}

    def add_animal(self, group, en, af, sci):
        en, af, sci = en.strip(), af.strip(), sci.strip()
        if group not in GROUP_NAMES or not en:
            return False, "Please give the English name and choose a group."
        with self.lock:
            if en in self.by_common:
                return True, self.label_json(self.by_common[en])
            add_my_species(group, en, af, sci)
            lab = Label(group, en, sci, "", af)
            self.labels.append(lab)
            self.by_common[en] = lab
            self.by_folder[nfc(lab.folder)] = lab
            self.by_folder[nfc(safe_name(en))] = lab
            return True, self.label_json(lab)

    def all_labels(self):
        return [self.label_json(l) for l in sorted(self.labels, key=lambda l: l.common)]

    def get(self, i):
        with self.lock:
            if 0 <= i < len(self.entries) and not self.entries[i].get("gone"):
                return self.entries[i]
        return None

    # ------------------------------------------------------------------ pictures
    def picture(self, e, size, box=""):
        """-> (bytes, content type). box 'x;y;w;h': a close-up of that part (the animal)."""
        p = e["path"]
        if box:
            from PIL import Image, ImageOps
            x, y, w, h = [float(v) for v in box.split(";")]
            im = None
            if p.suffix.lower() in {".jpg", ".jpeg"}:
                try:
                    im = Image.open(p)
                    im.draft("RGB", (3000, 3000))
                    im = ImageOps.exif_transpose(im).convert("RGB")
                except Exception:
                    im = None
            if im is None:
                im = load_image(p)
            W, H = im.size
            px, py = max(w, h * H / W) * 0.25, max(h, w * W / H) * 0.25
            im = im.crop((int(max(0, (x - px) * W)), int(max(0, (y - py) * H)),
                          int(min(W, (x + w + px) * W)), int(min(H, (y + h + py) * H))))
            im.thumbnail((1600, 1600))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=88)
            return buf.getvalue(), "image/jpeg"
        if size == "big" and p.suffix.lower() in BROWSER_EXTS and p.stat().st_size < 40_000_000:
            return p.read_bytes(), "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
        px = 360 if size == "thumb" else 1600
        key = hashlib.sha1(f"{p}|{e['mtime']}|{px}".encode()).hexdigest()
        cache = HERE / "cache" / "thumbs" / f"{key}.jpg"
        if cache.exists():
            return cache.read_bytes(), "image/jpeg"
        with _PICTURE_SLOTS:                 # at most 2 at a time: many at once froze the Mac
            if cache.exists():
                return cache.read_bytes(), "image/jpeg"
            im = None
            if p.suffix.lower() in {".jpg", ".jpeg"}:
                try:                         # JPEG: decode at a small size straight away (fast)
                    from PIL import Image, ImageOps
                    im = Image.open(p)
                    im.draft("RGB", (px, px))
                    im = ImageOps.exif_transpose(im).convert("RGB")
                except Exception:
                    im = None
            if im is None:
                im = load_image(p)
            im.thumbnail((px, px))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=82)
            data = buf.getvalue()
        if size == "thumb":
            try:
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_bytes(data)
            except OSError:
                pass
        return data, "image/jpeg"

    # ------------------------------------------------------------------ changes
    def _remove_empty(self, folder):
        try:
            if folder.resolve() == self.lib.resolve() or self.lib.resolve() not in folder.resolve().parents:
                return
            left = [x for x in folder.iterdir() if x.name != ".DS_Store"]
            if not left:
                for x in folder.iterdir():
                    os.remove(x)
                folder.rmdir()
        except OSError:
            pass

    def move(self, i, target, by_ai=False, no_animal_sub="No animal found"):
        """target: an English species name, or 'noanimal'. -> text for the page
        by_ai: moved by the AI looking again (not checked by a person)."""
        with self.lock:
            e = self.get(i)
            if e is None:
                return False, "This photo is no longer there - click Refresh."
            if target == "noanimal":
                new_label, folder = None, self.lib / "_No animal" / safe_name(no_animal_sub)
                status, kind = ("no animal" if by_ai else "checked"), "noanimal"
            else:
                new_label = self.by_common.get(target)
                if new_label is None:
                    return False, f"Unknown animal: {target}"
                folder = self.lib / safe_name(new_label.group) / new_label.folder
                status, kind = ("sorted" if by_ai else "checked"), "sorted"
            old_label = e["label"]
            files = [e["path"]] + e["companions"]
            if not all(f.exists() for f in files):
                return False, "This photo was moved or deleted outside this window - click Refresh."
            folder.mkdir(parents=True, exist_ok=True)
            tag = str(e["year"] or "moved")
            moved, first = [], None
            for f in files:
                if f.parent == folder:
                    moved.append(f)
                    first = first or f
                    continue
                if first is not None and not first.with_suffix(f.suffix).exists():
                    d = first.with_suffix(f.suffix)          # RAW keeps the name of its JPG
                else:
                    d = unique_destination(folder, f, tag)
                shutil.move(str(f), str(d))
                side = f.with_suffix(".xmp")
                if f.suffix.lower() in RAW_EXTS and side.exists():
                    shutil.move(str(side), str(d.with_suffix(".xmp")))
                add_correction(self.lib, f, d, new_label, status)
                moved.append(d)
                first = first or d
            if self.exif:
                old_kws = (old_label.keywords() if old_label else []) + ["CHECK ID"]
                new_kws = new_label.keywords() if new_label else []
                old_kws = [k for k in old_kws if k not in new_kws]
                for d in moved:
                    try:
                        self.exif.change_keywords(d, old_kws, new_kws)
                    except Exception as ex:
                        print(f"keywords failed for {d.name}: {ex}")
            self._remove_empty(e["path"].parent)
            e.update(path=moved[0], companions=moved[1:], kind=kind, label=new_label,
                     sub="" if new_label else no_animal_sub, text=None)
            where = f"{new_label.common} - {new_label.afrikaans}" if new_label and new_label.afrikaans \
                else (new_label.common if new_label else
                      (no_animal_sub if no_animal_sub != "No animal found" else "No animal"))
            return True, f"Moved to {where}"

    def delete_many(self, ids):
        """Many copies to the Trash in batches of 100 (one at a time is slow with thousands).
        -> (done, failed, message)"""
        todo = []
        with self.lock:
            for i in ids:
                e = self.get(int(i))
                if e is None:
                    continue
                files = [f for f in [e["path"]] + e["companions"] if f.exists()]
                files += [f.with_suffix(".xmp") for f in files
                          if f.suffix.lower() in RAW_EXTS and f.with_suffix(".xmp").exists()]
                todo.append((e, files))
        done, failed, msg = 0, 0, ""
        for k in range(0, len(todo), 100):
            batch = todo[k:k + 100]
            ok, err = _to_trash([f for _, fs in batch for f in fs])
            with self.lock:
                for e, files in batch:
                    if ok or not any(f.exists() for f in files):
                        for f in files:
                            if f.suffix.lower() != ".xmp":
                                add_correction(self.lib, f, "", None, "deleted")
                        e["gone"] = True
                        done += 1
                    else:
                        failed += 1
                folders = {e["path"].parent for e, _ in batch}
                for d in folders:
                    self._remove_empty(d)
            if not ok:
                msg = "Could not move some to the Trash: " + err
        return done, failed, msg or "Moved to the Trash (your original photos are still safe)."

    def delete(self, i):
        """Put this copy (and its RAW) in the Trash - the original photo is not touched."""
        with self.lock:
            e = self.get(i)
            if e is None:
                return False, "This photo is no longer there - click Refresh."
            files = [f for f in [e["path"]] + e["companions"] if f.exists()]
            files += [f.with_suffix(".xmp") for f in files
                      if f.suffix.lower() in RAW_EXTS and f.with_suffix(".xmp").exists()]
            ok, err = _to_trash(files)
            if not ok:
                return False, "Could not move it to the Trash: " + err
            for f in files:
                if f.suffix.lower() != ".xmp":
                    add_correction(self.lib, f, "", None, "deleted")
            self._remove_empty(e["path"].parent)
            e["gone"] = True
            return True, "Moved to the Trash (your original photo is still safe)."


def _to_trash(files):
    """Put files in the Trash. Finder does it best (Put Back works), but macOS can refuse that
    ('Not authorised to send Apple events to Finder'): then move them to the Trash ourselves.
    -> (ok, message)"""
    files = [Path(f) for f in files]
    if not files:
        return True, ""
    items = ", ".join('POSIX file "' + str(f).replace("\\", "\\\\").replace('"', '\\"') + '"' for f in files)
    try:
        r = subprocess.run(["osascript", "-e", f'tell application "Finder" to delete {{{items}}}'],
                           capture_output=True, text=True, timeout=120)
        if r.returncode == 0:
            return True, ""
        finder_error = r.stderr.strip()[:200]
    except Exception as e:
        finder_error = str(e)[:200]
    try:
        for f in files:
            if not f.exists():
                continue
            parts = f.resolve().parts
            trash = None
            if len(parts) > 2 and parts[1] == "Volumes":
                trash = Path("/", "Volumes", parts[2], ".Trashes", str(os.getuid()))
                try:
                    trash.mkdir(parents=True, exist_ok=True)
                except OSError:
                    trash = None
            if trash is None:
                trash = Path.home() / ".Trash"
            dest = trash / f.name
            n = 2
            while dest.exists():
                dest = trash / f"{f.stem} {n}{f.suffix}"
                n += 1
            shutil.move(str(f), str(dest))
        return True, ""
    except Exception as e:
        return False, f"{e} ({finder_error})"


def _delete_all_check(self):
    """Put ALL the Check me copies in the Trash at once (their originals are not touched).
    The log keeps them as 'deleted', so sorting the folder again does not bring them back."""
    try:
        import fcntl
        fh = open(HERE / "_recheck.lock", "a")
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fh.close()
    except OSError:
        return False, "The AI is still looking again at the Check me photos - wait until it has finished."
    with self.lock:
        items = [e for e in self.entries if e["kind"] == "check" and not e.get("gone")]
        done, folders = 0, set()
        for k in range(0, len(items), 100):
            chunk = items[k:k + 100]
            files = []
            for e in chunk:
                fs = [f for f in [e["path"]] + e["companions"] if f.exists()]
                fs += [f.with_suffix(".xmp") for f in fs
                       if f.suffix.lower() in RAW_EXTS and f.with_suffix(".xmp").exists()]
                files += fs
            if not files:
                continue
            ok, err = _to_trash(files)
            if not ok:
                return False, f"{done} photos went to the Trash, then it stopped: " + err
            for e in chunk:
                for f in [e["path"]] + e["companions"]:
                    add_correction(self.lib, f, "", None, "deleted")
                folders.add(e["path"].parent)
                e["gone"] = True
                done += 1
        for d in folders:
            self._remove_empty(d)
    return True, (f"{done} Check me photos are in the Trash. Your original photos are not touched.\n"
                  "Sorting those folders again will not bring them back. Changed your mind? "
                  "Take them out of the Trash before you empty it.")


PhotoLibrary.delete_all_check = _delete_all_check


def _change_keywords(self, path, remove, add):
    """Take keywords off and put others on, in one go."""
    args = []
    for k in remove:
        args += [f"-XMP-dc:Subject-={k}"]
    for k in add:
        args += [f"-XMP-dc:Subject-={k}", f"-XMP-dc:Subject+={k}"]
    ext = path.suffix.lower()
    if ext in EMBED_KEYWORD_EXTS:
        if ext in {".jpg", ".jpeg", ".tif", ".tiff"}:
            for k in remove:
                args += [f"-IPTC:Keywords-={k}"]
            for k in add:
                args += [f"-IPTC:Keywords-={k}", f"-IPTC:Keywords+={k}"]
            args += ["-IPTC:CodedCharacterSet=UTF8"]
        if args:
            self.run(["-overwrite_original", "-P"] + args + [str(path)])
    else:
        sidecar = path.with_suffix(".xmp")
        if sidecar.exists():
            self.run(["-overwrite_original"] + args + [str(sidecar)])
        elif add:
            self.run(["-o", str(sidecar)] + [a for a in args if "+=" in a] + [str(path)])


ExifTool.change_keywords = _change_keywords


def sort_is_busy():
    """True while the Wildlife Sorter app is sorting (it updates _run_status.txt as it goes)."""
    st = HERE / "_run_status.txt"
    try:
        return (time.time() - st.stat().st_mtime < 15 * 60
                and not st.read_text(encoding="utf-8").startswith("FINISHED"))
    except OSError:
        return False


class NoLibrary(Exception):
    pass


class _LibBox:
    """The Wildlife Library for the page - or none yet (nothing sorted, or the disc is not connected).
    Opened (and read) as soon as it is there."""
    def __init__(self):
        self.lib_obj, self._path = None, None
        self._lock = threading.Lock()

    def try_open(self, again=False):
        with self._lock:                # two page requests at the same moment must not open it twice
            return self._try_open(again)

    def _try_open(self, again):
        lib = _load_settings().get("library")
        if not lib or not Path(lib).is_dir() or is_moving():
            if self.lib_obj is not None and not Path(self.lib_obj.lib).is_dir():
                self.lib_obj = None                         # the disc was disconnected
            return self.lib_obj is not None
        if self.lib_obj is None or str(self._path) != str(lib):
            self.lib_obj, self._path = PhotoLibrary(lib), lib
            if not again:
                threading.Thread(target=self.lib_obj.scan, daemon=True).start()
        return True

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        if self.lib_obj is None:
            raise NoLibrary()
        return getattr(self.lib_obj, name)


def sort_status():
    """For the 'Sort the photos' tab: busy, how far, or what the last sorting said."""
    running = _sorting_running()
    text = _read_status(str(HERE / "_run_status.txt"))
    out = {"running": running, "moving": is_moving(), "choosing": _CHOOSING[0]}
    lib = _load_settings().get("library") or ""
    out["place"] = _place_text(lib)
    words = text.split()
    if running:
        if len(words) >= 3 and words[0] == "RUN":
            out.update(state="run", done=int(words[1]) if words[1].isdigit() else 0,
                       total=int(words[2]) if words[2].isdigit() else 0,
                       left="" if words[3:4] == ["merging"] else " ".join(words[3:5]))
        elif words and words[0] in ("LOADING", "FINDING"):
            out["state"] = words[0].lower()
        else:
            out["state"] = "busy"
    elif text.startswith("FINISHED"):
        shown = [ln for ln in text.strip().split("\n")[1:] if not ln.startswith("OPEN ")]
        out["state"] = "finished"
        out["summary"] = "\n".join(shown)[:3000]
        try:
            out["when"] = (HERE / "_run_status.txt").stat().st_mtime
        except OSError:
            pass
    else:
        out["state"] = "idle"
    return out


_CHOOSING = [False]


def _choose_and_sort():
    """'Choose folders to sort' on the page: the Mac's folder window, then the sorting program
    (which asks its own questions, as when folders are dropped on the app)."""
    if _CHOOSING[0]:
        return
    _CHOOSING[0] = True
    try:
        folders = _choose_folders("Choose the folder(s) of photos to sort")
    finally:
        _CHOOSING[0] = False
    if folders:
        _start_sorting(folders)


def viewer_main():
    import http.server
    import urllib.parse
    import urllib.request
    import webbrowser
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
    except Exception:
        pass

    if is_moving():
        tell("Your sorted photos are being moved to another disc right now.\n\n"
             "Double-click Wildlife Sorter to see how far it is.")
        return
    # already open? then just show it again
    for port in range(VIEWER_PORT, VIEWER_PORT + 10):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/hello", timeout=2) as r:
                answer = r.read().decode()
            if answer == f"wildlife {VIEWER_VERSION}":
                subprocess.run(["open", f"http://127.0.0.1:{port}/"])
                return
            if answer.startswith("wildlife"):          # an older version is still open: close it
                req = urllib.request.Request(f"http://127.0.0.1:{port}/api/quit", data=b"{}",
                                             headers={"X-Wildlife": "1"}, method="POST")
                urllib.request.urlopen(req, timeout=5).read()
                time.sleep(1.5)
        except Exception:
            pass

    photos = _LibBox()            # the main page also works without sorted photos (disc not connected...)
    photos.try_open()
    last_seen = [time.time()]

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, data, ctype="application/json", code=200):
            if not isinstance(data, (bytes, bytearray)):
                data = json.dumps(data).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store" if "json" in ctype or "html" in ctype
                             else "max-age=3600")
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_GET(self):
            last_seen[0] = time.time()
            u = urllib.parse.urlparse(self.path)
            q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
            try:
                if u.path == "/":
                    self._send(VIEWER_HTML.encode("utf-8"), "text/html; charset=utf-8")
                elif u.path == "/api/hello":
                    self._send(f"wildlife {VIEWER_VERSION}".encode(), "text/plain")
                elif u.path == "/api/status":
                    if not photos.try_open():
                        lib = _load_settings().get("library") or ""
                        self._send({"nolib": True, "lib": lib, "text": _place_text(lib),
                                    "moving": is_moving()})
                    else:
                        self._send({"ready": photos.ready, "scanned": photos.scanned, "lib": str(photos.lib),
                                    "drive": _drive_of(photos.lib) or "this Mac"})
                elif u.path == "/api/sort_status":
                    self._send(sort_status())
                elif u.path == "/api/showcase":
                    if not photos.try_open():
                        self._send({"photos": [], "nolib": True})
                    elif not photos.ready:
                        self._send({"photos": [], "wait": True, "scanned": photos.scanned})
                    else:
                        self._send({"photos": photos.showcase(int(q.get("n", 6)))})
                elif u.path == "/api/labels":
                    self._send(photos.all_labels())
                elif u.path == "/api/categories":
                    self._send(photos.categories())
                elif u.path == "/api/years":
                    self._send(photos.years_list())
                elif u.path == "/api/species":
                    self._send(photos.species_list())
                elif u.path == "/api/check":
                    self._send(photos.check_list())
                elif u.path == "/api/recheck_status":
                    try:
                        st = json.loads((HERE / RECHECK_STATUS).read_text())
                    except Exception:
                        st = {"state": "none"}
                    if st.get("state") not in ("done", "none") and not _lock_held("_recheck.lock") \
                            and time.time() - (HERE / RECHECK_STATUS).stat().st_mtime > 20:
                        # nothing is running any more (stopped, or the Mac restarted): do not wait forever
                        st = {"state": "done", "summary": "The AI is not looking again any more (it was "
                              "stopped). Nothing is lost: photos it already moved stay moved, the rest "
                              "are still in Check me."}
                        try:
                            (HERE / RECHECK_STATUS).write_text(json.dumps(st))
                        except OSError:
                            pass
                        try:
                            (HERE / RECHECK_STOP).unlink()
                        except OSError:
                            pass
                    self._send(st)
                elif u.path == "/api/search":
                    self._send(photos.search(q.get("q", ""), q.get("species", ""), int(q.get("offset", 0)),
                                             sub=q.get("sub", ""), limit=int(q.get("limit", 120)),
                                             year=q.get("year", "")))
                elif u.path == "/api/copy_status":
                    try:
                        st = json.loads(EXPORT_STATUS.read_text())
                    except Exception:
                        st = {}
                    st["busy"] = _lock_held("_exporting.lock")
                    self._send(st)
                elif u.path == "/api/focus_status":
                    try:
                        st = json.loads((HERE / FOCUS_STATUS).read_text())
                    except Exception:
                        st = {"state": "none"}
                    if st.get("state") not in ("done", "none") and not _lock_held(FOCUS_LOCK) \
                            and time.time() - (HERE / FOCUS_STATUS).stat().st_mtime > 30:
                        st = {"state": "done", "stopped": True}       # it was stopped (or the Mac restarted)
                    self._send(st)
                elif u.path.startswith("/api/photo/"):
                    e = photos.get(int(u.path.rsplit("/", 1)[1]))
                    if e is None:
                        self._send({"error": "gone"}, code=404)
                    else:
                        data, ctype = photos.picture(e, q.get("size", "thumb"), q.get("box", ""))
                        self._send(data, ctype)
                else:
                    self._send({"error": "not found"}, code=404)
            except NoLibrary:
                self._send({"error": "nolib"}, code=409)
            except Exception as ex:
                self._send({"error": f"{type(ex).__name__}: {ex}"}, code=500)

        def do_POST(self):
            last_seen[0] = time.time()
            if self.headers.get("X-Wildlife") != "1":      # only our own page may change things
                self._send({"error": "no"}, code=403)
                return
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                path = urllib.parse.urlparse(self.path).path
                if path == "/api/move":
                    t = body["target"]
                    if t == "people" or t.startswith("other:"):
                        sub = "People" if t == "people" else safe_name(t[6:])
                        ok, msg = photos.move(int(body["id"]), "noanimal", no_animal_sub=sub)
                    else:
                        ok, msg = photos.move(int(body["id"]), t)
                    self._send({"ok": ok, "message": msg})
                elif path == "/api/renamecategory":
                    ok, res = photos.rename_category(body.get("old", ""), body.get("new", ""))
                    self._send({"ok": ok, "name": res} if ok else {"ok": False, "message": res})
                elif path == "/api/removecategory":
                    ok, res = photos.remove_category(body.get("name", ""))
                    self._send({"ok": ok, "back": res} if ok else {"ok": False, "message": res})
                elif path == "/api/addcategory":
                    ok, res = photos.add_category(body.get("name", ""))
                    self._send({"ok": ok, "name": res} if ok else {"ok": False, "message": res})
                elif path == "/api/addanimal":
                    ok, res = photos.add_animal(body.get("group", ""), body.get("en", ""),
                                                body.get("af", ""), body.get("sci", ""))
                    self._send({"ok": ok, "label": res} if ok else {"ok": False, "message": res})
                elif path == "/api/delete_all_check":
                    ok, msg = photos.delete_all_check()
                    self._send({"ok": ok, "message": msg})
                elif path == "/api/delete":
                    ok, msg = photos.delete(int(body["id"]))
                    self._send({"ok": ok, "message": msg})
                elif path == "/api/move_many":
                    # ticked photos: all to one animal (or People / No animal), or all to the Trash
                    target, done, failed, last = body.get("target", ""), 0, 0, ""
                    if target == "trash" and len(body.get("ids", [])) > 1:
                        done, failed, last = photos.delete_many(body.get("ids", []))
                        self._send({"ok": done > 0, "done": done, "failed": failed, "message": last})
                        return
                    for i in body.get("ids", []):
                        try:
                            if target == "trash":
                                ok, last = photos.delete(int(i))
                            elif target == "people" or target.startswith("other:"):
                                sub = "People" if target == "people" else safe_name(target[6:])
                                ok, last = photos.move(int(i), "noanimal", no_animal_sub=sub)
                            else:
                                ok, last = photos.move(int(i), target)
                        except Exception as ex:
                            ok, last = False, str(ex)
                        done += bool(ok)
                        failed += not ok
                    self._send({"ok": done > 0, "done": done, "failed": failed, "message": last})
                elif path in ("/api/reveal", "/api/open"):
                    e = photos.get(int(body["id"]))
                    if e:
                        subprocess.run(["open", "-R", str(e["path"])] if path == "/api/reveal"
                                       else ["open", str(e["path"])])
                    self._send({"ok": bool(e)})
                elif path == "/api/home":
                    start_home_in_background()
                    self._send({"ok": True})
                elif path == "/api/change_place":
                    start_home_in_background("place")
                    self._send({"ok": True})
                elif path == "/api/export":
                    start_home_in_background("export")
                    self._send({"ok": True})
                elif path == "/api/focus_scores":
                    self._send(photos.focus_scores(body.get("ids", [])))
                elif path == "/api/focus_start":
                    what, n = photos.focus_start(body.get("ids", []))
                    self._send({"ok": True, "state": what, "todo": n})
                elif path == "/api/best_start":
                    n, blur = int(body.get("n", 100)), int(body.get("blur", 50))
                    jobs, animals, nphotos, missing = photos.best_plan(n, blur)
                    if not jobs:
                        self._send({"ok": False, "message": "There are no measured sharp photos yet.\n\n"
                                    "First choose All animals and click Measure the focus."})
                    else:
                        (HERE / BEST_JOB).write_text(json.dumps({"n": n, "jobs": jobs, "animals": animals,
                                                                "photos": nphotos, "missing": missing}))
                        start_home_in_background("best")
                        self._send({"ok": True})
                elif path == "/api/focus_stop":
                    try:
                        (HERE / FOCUS_STOP).write_text("stop")
                    except OSError:
                        pass
                    self._send({"ok": True})
                elif path == "/api/recheck":
                    self._send({"ok": start_recheck_in_background()})
                elif path == "/api/recheck_stop":
                    try:
                        (HERE / RECHECK_STOP).write_text("stop")
                        self._send({"ok": True})

                        def make_sure():          # an older run does not know the Stop button: end it
                            time.sleep(60)
                            if _lock_held("_recheck.lock") and (HERE / RECHECK_STOP).exists():
                                subprocess.run(["pkill", "-TERM", "-f", "wildlife_sorter[.]py --recheck"])
                        threading.Thread(target=make_sure, daemon=True).start()
                    except OSError as ex:
                        self._send({"ok": False, "message": str(ex)})
                elif path == "/api/sort_choose":
                    if is_moving():
                        self._send({"ok": False, "message": "Your sorted photos are being moved to another "
                                    "disc right now. Please sort when the move has finished."})
                    else:
                        threading.Thread(target=_choose_and_sort, daemon=True).start()
                        self._send({"ok": True})
                elif path == "/api/sort_stop":
                    subprocess.run(["pkill", "-TERM", "-f", "wildlife_sorter[.]py --app2"])
                    self._send({"ok": True})
                elif path == "/api/refresh":
                    if photos.try_open(again=True):
                        threading.Thread(target=photos.scan, daemon=True).start()
                    self._send({"ok": True})
                elif path == "/api/quit":
                    self._send({"ok": True})
                    threading.Thread(target=server.shutdown, daemon=True).start()
                else:
                    self._send({"error": "not found"}, code=404)
            except NoLibrary:
                self._send({"ok": False, "message": "Your sorted photos cannot be found (is the disc connected?)."})
            except Exception as ex:
                self._send({"ok": False, "message": f"Something went wrong: {type(ex).__name__}: {ex}"})

    server = None
    for port in range(VIEWER_PORT, VIEWER_PORT + 10):
        try:
            server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            continue
    if server is None:
        tell("The library window could not be started (no free port). Please restart the Mac and try again.")
        return
    server.daemon_threads = True

    def watchdog():                 # stop by itself when the browser page has been closed for a while
        while True:
            time.sleep(30)
            if time.time() - last_seen[0] > 20 * 60:
                server.shutdown()
                return

    threading.Thread(target=watchdog, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print("Library window:", url)
    if subprocess.run(["open", url]).returncode != 0:
        webbrowser.open(url)
    try:
        server.serve_forever()
    finally:
        if photos.lib_obj is not None and photos.lib_obj.exif:
            photos.lib_obj.exif.close()


VIEWER_HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Wildlife Sorter</title>
<style>
:root{--bg:#f6f3ec;--card:#fff;--ink:#2b2a26;--soft:#6f6a5f;--line:#e2dccf;--accent:#5b6e3a;--accent2:#47592b;--warn:#a2462e}
*{box-sizing:border-box}
body{margin:0;font:17px/1.45 -apple-system,BlinkMacSystemFont,"Helvetica Neue",sans-serif;background:var(--bg);color:var(--ink)}
header{background:#2f3a22;color:#f3efe4;position:sticky;top:0;z-index:5}
.hrow{display:flex;align-items:center;gap:24px;padding:12px 28px}
.hrow2{background:#3e4b2d;padding:8px 28px}
.mainnav{display:flex;gap:10px}
.mainnav button{background:transparent;color:#f3efe4;border:2px solid #6b7a52;padding:10px 22px;border-radius:10px;font-size:19px;font-weight:600;cursor:pointer}
.mainnav button.on{background:#f3efe4;color:#2f3a22;border-color:#f3efe4}
.showcase{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-bottom:22px}
.showcase figure{margin:0;position:relative;border-radius:12px;overflow:hidden;background:#ddd6c5;aspect-ratio:3/2;cursor:pointer}
.showcase img{width:100%;height:100%;object-fit:cover;display:block;transition:transform .4s}
.showcase figure:hover img{transform:scale(1.03)}
.showcase figcaption{position:absolute;left:0;right:0;bottom:0;padding:22px 14px 9px;color:#fff;font-size:16px;background:linear-gradient(transparent,rgba(0,0,0,.65))}
.sortcard{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:22px 26px;margin-bottom:18px}
.sortcard h2{margin:0 0 6px}
.btn.bigbtn{font-size:20px;padding:14px 28px;border-radius:12px}
header h1{font-size:21px;margin:0;font-weight:650;letter-spacing:.2px}
nav{display:flex;gap:6px}
nav button{background:transparent;color:#e6e0cf;border:0;padding:9px 16px;border-radius:8px;font-size:17px;cursor:pointer}
nav button.on{background:#f3efe4;color:#2f3a22;font-weight:600}
header .right{margin-left:auto;display:flex;gap:10px}
.btn{font-size:16px;padding:9px 16px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--ink);cursor:pointer}
.btn:hover{border-color:#bfb6a2}
.btn.main{background:var(--accent);border-color:var(--accent);color:#fff}
.btn.main:hover{background:var(--accent2)}
.btn.warn{color:var(--warn)}
header .btn{background:transparent;color:#e6e0cf;border-color:#55623f}
header .place{color:#cfc8b4;font-size:15px;align-self:center;margin-right:6px}
main{padding:24px 28px 60px;max-width:1500px;margin:0 auto}
.muted{color:var(--soft)}
.big{font-size:20px}
#toast{position:fixed;bottom:24px;left:50%;transform:translateX(-50%);background:#2f3a22;color:#fff;padding:12px 22px;border-radius:10px;font-size:17px;opacity:0;transition:opacity .25s;pointer-events:none;z-index:50}
#toast.show{opacity:1}
/* check me */
.check{display:grid;grid-template-columns:minmax(0,1fr) 380px;gap:24px;align-items:start}
.photo{background:#1d1d1b;border-radius:12px;display:flex;align-items:center;justify-content:center;min-height:60vh;overflow:hidden}
.photo img{max-width:100%;max-height:76vh;display:block}
.panel{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px}
.panel h2{margin:0 0 4px;font-size:22px}
.guess{display:flex;align-items:center;gap:12px;width:100%;text-align:left;margin:8px 0;padding:12px 14px;border:1px solid var(--line);border-radius:10px;background:#fbfaf6;cursor:pointer;font-size:17px}
.guess:hover{border-color:var(--accent);background:#f2f4ea}
.guess .key{flex:none;width:28px;height:28px;border-radius:6px;background:#e9e4d6;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:15px}
.guess .af{color:var(--soft)}
.guess .pct{margin-left:auto;color:var(--soft);font-size:15px}
.row{display:flex;gap:8px;margin-top:8px}
input[type=text],input[type=search]{font-size:17px;padding:10px 12px;border:1px solid #cfc7b5;border-radius:8px;width:100%;background:#fff}
hr{border:0;border-top:1px solid var(--line);margin:18px 0}
.small{font-size:14px}
/* find */
.searchbar{display:flex;gap:10px;margin-bottom:16px}
.searchbar input{font-size:20px;padding:12px 16px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:14px}
.tile{background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden;cursor:pointer}
.tile:hover{border-color:var(--accent)}
.tile img{width:100%;aspect-ratio:3/2;object-fit:cover;display:block;background:#ddd6c6}
.tile{position:relative}
.gridhead{grid-column:1/-1;margin:14px 0 0;font-size:17px;color:var(--soft);font-weight:600}
.catsel{font-size:16px;padding:8px 10px;border-radius:8px;border:1px solid var(--line);background:#fff;color:var(--ink)}
.tick{position:absolute;top:8px;left:8px;width:30px;height:30px;border-radius:7px;background:rgba(255,255,255,.85);border:2px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,.35);display:flex;align-items:center;justify-content:center;font-size:20px;font-weight:700;color:#fff;cursor:pointer}
.tile.ticked{outline:4px solid #5d7a2e;outline-offset:-4px}
.tile.ticked .tick{background:#5d7a2e;border-color:#5d7a2e}
#tickbar{position:fixed;left:0;right:0;bottom:0;background:#2f3a22;color:#fff;padding:12px 20px;display:flex;gap:10px;align-items:center;flex-wrap:wrap;z-index:40;box-shadow:0 -2px 10px rgba(0,0,0,.25)}
#tickbar input{font-size:16px;padding:8px 10px;border-radius:8px;border:0;flex:0 1 340px;min-width:220px}
#tickbar .btn{background:#fff;color:#2f3a22;border-color:#fff}
#tickbar .btn.warn{background:transparent;color:#ffb4a8;border-color:#ffb4a8}
#tickbar .btn.plain{background:transparent;color:#fff;border-color:#8a9a6a}
body.ticking{padding-bottom:80px}
.tile div{padding:7px 10px;font-size:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.fbadge{position:absolute;top:8px;right:8px;padding:3px 9px;border-radius:6px;font-size:14px;font-weight:700;color:#fff;box-shadow:0 1px 4px rgba(0,0,0,.35)}
.fb-blur{background:#b03a24}.fb-soft{background:#c58a12}.fb-sharp{background:#4f7a28}.fb-none{background:#77736a}
.focuspick{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 20px;margin-bottom:18px}
.focuspick select{font-size:17px;padding:9px 10px;border-radius:8px;border:1px solid #cfc7b5;background:#fff;max-width:100%}
.bar{height:14px;background:#e6e0d0;border-radius:7px;overflow:hidden;margin:14px auto;max-width:520px}.bar>div{height:100%;background:var(--accent)}
.tag{display:inline-block;font-size:12px;padding:1px 7px;border-radius:5px;background:#efe3c6;color:#7a5a12;margin-left:4px}
/* species */
.printonly{display:none}
@media print{header,.noprint,#toast,.muted.small{display:none!important}.printonly{display:block}main{padding:0}tr{break-inside:avoid}}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:12px;overflow:hidden}
th,td{text-align:left;padding:10px 14px;border-bottom:1px solid var(--line)}
th{font-size:14px;color:var(--soft);font-weight:600;background:#faf8f2;cursor:pointer;user-select:none}
tbody tr{cursor:pointer}
tbody tr:hover{background:#f4f6ee}
td.n{text-align:right;font-variant-numeric:tabular-nums}
td.sci{font-style:italic;color:var(--soft)}
.groupchips{display:flex;gap:8px;margin:0 0 14px;flex-wrap:wrap}
.sortbar{display:flex;gap:8px;align-items:center;margin:0 0 14px;flex-wrap:wrap;color:var(--soft)}
.chip{padding:6px 14px;border-radius:20px;border:1px solid var(--line);background:var(--card);cursor:pointer;font-size:15px}
.chip.on{background:var(--accent);color:#fff;border-color:var(--accent)}
.stats{display:flex;gap:14px;margin-bottom:18px;flex-wrap:wrap}
.stat{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 20px;min-width:170px}
.stat b{display:block;font-size:28px}
/* big view */
#view{position:fixed;inset:0;background:rgba(20,20,18,.94);display:none;z-index:20;color:#eee}
#view.show{display:grid;grid-template-columns:minmax(0,1fr) 360px}
#view .pic{display:flex;align-items:center;justify-content:center;padding:20px}
#view .pic img{max-width:100%;max-height:92vh}
#view .side{background:#24241f;padding:22px;overflow:auto}
#view .side h2{margin:0;font-size:22px}
#view .btn{background:#33332d;color:#eee;border-color:#4a4a42}
#view .btn.main{background:var(--accent);border-color:var(--accent)}
#view .btn.warn{color:#f0a48f}
#view .muted{color:#aaa79c}
#view input{background:#fff;color:#222}
.loading{padding:60px;text-align:center}
#newanimal{position:fixed;inset:0;background:rgba(20,20,18,.55);z-index:40;display:flex;align-items:center;justify-content:center}
#newanimal .modal{background:#fff;color:var(--ink);border-radius:14px;padding:26px;width:520px;max-width:94vw}
#newanimal h2{margin:0 0 6px;font-size:22px}
#newanimal label{display:block;margin-top:12px;font-size:15px;color:var(--soft)}
#newanimal input,#newanimal select{margin-top:4px;font-size:17px;padding:9px 11px;border:1px solid #cfc7b5;border-radius:8px;width:100%;color:var(--ink);background:#fff}
</style></head><body>
<header>
 <div class="hrow">
  <h1>Wildlife Sorter</h1>
  <div class="mainnav">
    <button id="m-sort" onclick="showMain('sort')">1. Sort the photos</button>
    <button id="m-sorted" onclick="showMain('sorted')">2. Sorted Photos</button>
  </div>
  <div class="right"><span id="place" class="place"></span></div>
 </div>
 <div class="hrow hrow2" id="subbar" style="display:none">
  <nav>
    <button id="t-check" onclick="CHECKMODE='grid';show('check')">Check me</button>
    <button id="t-find" onclick="show('find')">Find photos</button>
    <button id="t-species" onclick="show('species')">Species list</button>
    <button id="t-years" onclick="show('years')">Years</button>
    <button id="t-focus" onclick="show('focus')">Focus</button>
  </nav>
  <div class="right">
    <button class="btn" onclick="exportCopy()" title="A neat copy of your sorted photos on another disc">Copy to another disc</button>
    <button class="btn" onclick="changePlace()" title="Move your sorted photos to another disc">Move to another disc</button>
    <button class="btn" onclick="refresh()" title="Read the library again (after sorting more photos)">Refresh</button>
  </div>
 </div>
</header>
<main id="main"><div class="loading big">Opening Wildlife Sorter...</div></main>
<div id="view"></div>
<div id="toast"></div>
<datalist id="animals"></datalist>
<script>
let LABELS=[], CATS=[], CHECK=[], CI=0, TAB='check', RESULTS=[], VI=-1, SPECIES=null, LASTSUB='', SORT=(()=>{try{return localStorage.getItem('wsSort')||'en'}catch(e){return 'en'}})(), GROUP='';
const $=s=>document.querySelector(s);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const both=(en,af)=>af?`${esc(en)} <span class="af">– ${esc(af)}</span>`:esc(en);
const get=u=>fetch(u).then(r=>r.json());
const post=(u,b)=>fetch(u,{method:'POST',headers:{'Content-Type':'application/json','X-Wildlife':'1'},body:JSON.stringify(b||{})}).then(r=>r.json());
async function recheck(){
  if(!confirm('The AI looks again at all '+CHECK.length+' Check me photos - harder than the first time '
    +'(also bursts of the same animal together, and bridges, rocks and landscapes count as "no animal").\n\n'
    +'Photos it is now sure about go into their animal folder. The rest stay in Check me.\n\n'
    +'It also learns from your own sorted photos first (up to 40 of each animal), so a Gemsbok that looks like your Gemsbok photos is recognised. '
    +'The first time this takes 1 to 2 hours; after that only new photos are added.\n\n'
    +'This can take a while (about 1 photo a second). You can carry on with Find photos meanwhile.')) return;
  await post('/api/recheck'); watchRecheck();
}
async function watchRecheck(){
  while(true){
    const s=await get('/api/recheck_status');
    if(s.state==='done'){
      STOPPING=false;
      $('#main').innerHTML=`<div class="loading"><h2>Finished looking again</h2><p class="big" style="white-space:pre-line">${esc(s.summary||'')}</p><button class="btn main" onclick="refresh()">Show Check me</button></div>`;
      return;
    }
    if(TAB==='check'&&MAIN==='sorted'){
      const what=s.state==='looking'?`Looking: ${s.done.toLocaleString()} of ${s.total.toLocaleString()} photos`
        :s.state==='moving'?`Done looking - now putting the photos in their folders: ${s.done.toLocaleString()} of ${s.total.toLocaleString()} (${(s.moved||0).toLocaleString()} moved so far)`
        :s.state==='learning'?`First learning from your own sorted photos: ${s.done.toLocaleString()} of ${s.total.toLocaleString()} (only the first time takes long)`
        :s.state==='testing'?'Testing what it learned from your photos...'
        :(s.state==='loading'?'Starting the AI...':'Reading the library...');
      $('#main').innerHTML=`<div class="loading big">The AI is looking again at the Check me photos<br><span class="muted">${what}</span>
        <p>${STOPPING?'<span class="muted">Stopping after this photo...</span>':'<button class="btn warn" onclick="stopRecheck()">Stop</button>'}</p></div>`;
    }
    await new Promise(r=>setTimeout(r,2000));
  }
}
function toast(t){const e=$('#toast');e.textContent=t;e.classList.add('show');clearTimeout(e._t);e._t=setTimeout(()=>e.classList.remove('show'),2600)}
function labelFromInput(v){
  v=(v||'').trim().toLowerCase(); if(!v) return null;
  const plain=s=>s.normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
  const pv=plain(v);
  return LABELS.find(l=>plain(l.en+(l.af?' – '+l.af:''))===pv)||LABELS.find(l=>plain(l.en)===pv||plain(l.af)===pv)
    ||(LABELS.filter(l=>plain(l.en).includes(pv)||plain(l.af).includes(pv)).length===1?LABELS.find(l=>plain(l.en).includes(pv)||plain(l.af).includes(pv)):null);
}
async function waitReady(){
  while(true){const s=await get('/api/status'); if(s.ready) return true;
    if(s.nolib){
      if(MAIN==='sorted') $('#main').innerHTML=`<div class="loading"><p class="big" style="white-space:pre-line">${esc(s.moving?'Your sorted photos are being moved to another disc right now.':s.text)}</p>
        ${s.lib?'<p class="muted">Connect the disc, then click Try again.</p><button class="btn main" onclick="showMain(\'sorted\')">Try again</button>'
          :'<p class="muted">Sort a folder of photos first (tab 1) - your Wildlife Library is made then.</p><button class="btn main" onclick="showMain(\'sort\')">1. Sort the photos</button>'}</div>`;
      return false;
    }
    $('#main').innerHTML=`<div class="loading big">Reading your Wildlife Library...<br><span class="muted">${s.scanned.toLocaleString()} photos so far</span></div>`;
    await new Promise(r=>setTimeout(r,700));}
}
let MAIN='sort', LIBSTARTED=false, SORTWAS=null, SHOWCASE=null;
function showMain(m){
  MAIN=m; try{localStorage.setItem('wsMain',m)}catch(e){}
  $('#m-sort').classList.toggle('on',m==='sort'); $('#m-sorted').classList.toggle('on',m==='sorted');
  $('#subbar').style.display=m==='sorted'?'':'none';
  closeView&&closeView();
  if(m==='sort'){if(typeof TICKED!=='undefined'&&TICKED.size){TICKED.clear();drawTickbar()} drawSort()}
  else if(!LIBSTARTED) startLibrary(); else if(LIBSTALE){LIBSTALE=false;refresh()} else show(TAB);
}
async function start(){
  let m='sort'; try{m=localStorage.getItem('wsMain')||'sort'}catch(e){}
  watchSort();
  showMain(m);
}
/* ---------------- 1. Sort the photos */
async function drawSort(){
  if(MAIN!=='sort') return;
  const s=await get('/api/sort_status'); if(MAIN!=='sort') return;
  if(SHOWCASE===null) loadShowcase();
  LASTSORT=s; drawSortPage(s);
}
let LASTSORT=null, SHOWWAIT=false, SHOWNOLIB=false;
async function loadShowcase(){   /* the library is read first (a minute with many photos): ask again until then */
  SHOWCASE=[];
  for(let k=0;k<200;k++){
    let r; try{r=await get('/api/showcase?n=6')}catch(e){r={wait:true}}
    SHOWWAIT=!!r.wait; SHOWNOLIB=!!r.nolib;
    if(!r.wait){SHOWCASE=r.photos||[]; break}
    if(MAIN==='sort'&&VI<0) drawSortPage(LASTSORT);
    await new Promise(res=>setTimeout(res,3000));
  }
  SHOWWAIT=false; if(MAIN==='sort'&&VI<0) drawSortPage(LASTSORT);
}
function drawSortPage(s){
  if(!s||MAIN!=='sort') return;
  const pics=(SHOWCASE||[]).length?`<div class="showcase">${SHOWCASE.map((p,i)=>`<figure onclick="openShow(${i})"><img src="/api/photo/${p.id}?size=big" alt=""><figcaption>${both(p.en,p.af)}${p.year?' &middot; '+p.year:''}</figcaption></figure>`).join('')}</div>
     <p class="muted small" style="margin:-12px 0 18px;text-align:right">Some of your sharpest photos - a different set every time. <a href="#" onclick="SHOWCASE=null;drawSort();return false">Show others</a></p>`
    :SHOWWAIT?`<div class="showcase">${'<figure style="cursor:default"></figure>'.repeat(6)}</div><p class="muted small" style="margin:-12px 0 18px;text-align:right">Reading your Wildlife Library - your photos come in a moment...</p>`
    :SHOWNOLIB?''
    :`<p class="muted small" style="margin:0 0 18px">Your sharpest photos are shown here once their focus is measured (2. Sorted Photos - Focus).</p>`;
  let box;
  if(s.moving){
    box=`<h2>Your sorted photos are being moved to another disc</h2><p class="big">Please sort more photos when the move has finished.</p>`;
  } else if(s.running){
    const pct=s.total?Math.round(100*s.done/s.total):0;
    const what=s.state==='run'?`Sorting: <b>${s.done.toLocaleString()}</b> of <b>${s.total.toLocaleString()}</b> photos${s.left?` &middot; about ${esc(s.left)} left`:''}`
      :s.state==='loading'?'Starting the AI...':s.state==='finding'?'Looking for the photos in the folders...':'Busy...';
    box=`<h2>Wildlife Sorter is sorting</h2><p class="big">${what}</p>
      ${s.state==='run'?`<div class="bar" style="margin:14px 0;max-width:none"><div style="width:${pct}%"></div></div>`:''}
      <p class="muted">You can carry on working on the Mac, and look at your sorted photos in tab 2 meanwhile.</p>
      <div class="row" style="flex-wrap:wrap"><button class="btn main" onclick="chooseSort()">Add more folders to the list…</button>
      <button class="btn warn" onclick="stopSort()">Stop sorting</button></div>`;
  } else {
    box=`<h2>Sort photos</h2>
      <p class="big">Choose one or more folders with photos. The AI finds the animals and puts each photo in its animal's folder in your Wildlife Library.</p>
      <p><button class="btn main bigbtn" onclick="chooseSort()">${s.choosing?'A window to choose the folders is open…':'Choose folders to sort…'}</button></p>
      <p class="muted small">A Mac window comes up to choose the folders, then a question or two (look behind this browser window if you do not see it).
        Folders sorted before are not sorted again - only new photos are added. You can also drop folders on the Wildlife Sorter icon.</p>
      ${s.state==='finished'&&s.summary?`<div style="border-top:1px solid var(--line);margin-top:16px;padding-top:14px"><b>The last sorting${s.when?' ('+new Date(s.when*1000).toLocaleString([], {dateStyle:'medium',timeStyle:'short'})+')':''}:</b>
        <p style="white-space:pre-line;margin:6px 0 12px">${esc(s.summary)}</p><button class="btn" onclick="showMain('sorted')">See them in 2. Sorted Photos</button></div>`:''}`;
  }
  $('#main').innerHTML=pics+`<div class="sortcard">${box}<p class="muted small" style="margin:14px 0 0">${esc(s.place)}</p></div>`;
}
function openShow(i){RESULTS=SHOWCASE;VI=i;drawView()}
async function chooseSort(){
  const r=await post('/api/sort_choose');
  if(!r.ok){alert(r.message);return}
  toast('A window to choose the folders is open (maybe behind this browser window)');
  setTimeout(drawSort,800);
}
async function stopSort(){
  if(!confirm('Stop sorting?\n\nNothing is lost - sort the same folders again later and it carries on where it stopped.')) return;
  await post('/api/sort_stop'); toast('Stopping...'); setTimeout(drawSort,1500);
}
async function watchSort(){   /* keeps tab 1 up to date; after sorting, tab 2 is read again */
  while(true){
    try{
      const s=await get('/api/sort_status');
      if(SORTWAS===true&&!s.running&&LIBSTARTED){post('/api/refresh').then(()=>{LIBSTALE=true})}
      SORTWAS=s.running;
      if(MAIN==='sort'&&VI<0){LASTSORT=s;drawSortPage(s)}
    }catch(e){}
    await new Promise(r=>setTimeout(r,SORTWAS?3000:6000));
  }
}
let LIBSTALE=false;
/* ---------------- 2. Sorted Photos */
async function startLibrary(){
  $('#main').innerHTML='<div class="loading big">Opening your Wildlife Library...</div>';
  if(!await waitReady()) return;
  LIBSTARTED=true;
  const st=await get('/api/status'); $('#place').textContent='Kept on: '+st.drive;
  LABELS=await get('/api/labels'); CATS=await get('/api/categories');
  $('#animals').innerHTML=LABELS.map(l=>`<option value="${esc(l.en+(l.af?' – '+l.af:''))}">`).join('');
  CHECK=await get('/api/check'); CI=0;
  if(MAIN!=='sorted') return;
  show(CHECK.length?'check':'find');
  const rs=await get('/api/recheck_status');
  if(['starting','reading','loading','learning','testing','looking','moving'].includes(rs.state)){show('check');watchRecheck();}
}
function show(t){
  TAB=t; ['check','find','species','years','focus'].forEach(x=>$('#t-'+x).classList.toggle('on',x===t));
  if(typeof TICKED!=='undefined'&&TICKED.size){TICKED.clear();drawTickbar()}
  if(t==='check'&&TAB_BEFORE!=='check') CHECKMODE='grid';
  TAB_BEFORE=t;
  $('#t-check').textContent=`Check me (${CHECK.length})`;
  if(t==='check') drawCheck(); else if(t==='find') drawFind(); else if(t==='years') drawYears(); else if(t==='focus') drawFocus(); else drawSpecies();
}
/* ---------------- focus: is the animal sharp? */
let FOCUS=[], FOCUSWHAT='', FOCUSYEAR='', FOCUSTITLE='', FOCUSBUSY=false, FOCUSSHOW=120, FOCUSKEY='';
let FOCUSBEST=(()=>{try{return localStorage.getItem('wsFocusOrder')!=='worst'}catch(e){return true}})();  /* sharpest first */
let BLURBELOW=(()=>{try{return +localStorage.getItem('wsBlur2')||50}catch(e){return 50}})();
const SOFTBAND=20;
function strictName(v){return v<=40?'Mild':v<=55?'Normal':v<=65?'Strict':'Very strict'}
function focusBand(p){if(p.focus==null) return 'none'; return p.focus<BLURBELOW?'blur':p.focus<BLURBELOW+SOFTBAND?'soft':'sharp'}
const BANDNAME={blur:'Blurry',soft:'A bit soft',sharp:'Sharp',none:'Not measured'};
async function drawFocus(){
  await ensureSpecies(); if(TAB!=='focus') return;
  const sp=[...SPECIES.species].sort((a,b)=>a.en.localeCompare(b.en));
  const oth=Object.entries(SPECIES.others||{}).filter(([k,n])=>n>0).sort((a,b)=>a[0].localeCompare(b[0]));
  const opt=(v,t)=>`<option value="${esc(v)}" ${v===FOCUSWHAT?'selected':''}>${t}</option>`;
  $('#main').innerHTML=`<div class="focuspick">
    <h2 style="margin:0 0 4px">Check the focus</h2>
    <p class="muted" style="margin:0 0 14px">Choose the photos. The program finds the animal in each photo and measures if <b>the animal</b> is sharp
      (a blurred background is fine). You see the sharpest photos first. Nothing happens to your photos unless you tick them and click Delete.</p>
    <div class="row" style="flex-wrap:wrap;align-items:center">
      <select id="f-what" onchange="FOCUSWHAT=this.value;pickFocus()"><option value="">Which photos? Choose…</option>
        ${opt('all','All animals ('+SPECIES.photos.toLocaleString()+')')}
        ${SPECIES.check?opt('check','Check me ('+SPECIES.check.toLocaleString()+')'):''}
        <optgroup label="Animals">${sp.map(s=>opt('sp:'+s.en,esc(s.en)+(s.af?' – '+esc(s.af):'')+' ('+s.n.toLocaleString()+')')).join('')}</optgroup>
        ${oth.length?`<optgroup label="My categories and other photos">${oth.map(([k,n])=>opt('sub:'+k,esc(k)+' ('+n.toLocaleString()+')')).join('')}</optgroup>`:''}
      </select>
      <select id="f-year" onchange="FOCUSYEAR=this.value;if(FOCUSWHAT)pickFocus()"><option value="">All years</option>${Array.from({length:new Date().getFullYear()-1989},(_,i)=>new Date().getFullYear()-i).map(y=>`<option ${String(y)===FOCUSYEAR?'selected':''}>${y}</option>`).join('')}</select>
      <button class="btn main" onclick="focusChosen()">Measure the focus</button>
    </div>
    <div class="row" style="flex-wrap:wrap;align-items:center;margin-top:14px">
      <b>How strict?</b>
      <span class="muted">Mild</span>
      <input id="f-strict" type="range" min="20" max="80" value="${BLURBELOW}" style="width:260px"
        oninput="$('#f-sv').textContent=strictName(+this.value)+' (blurry below '+this.value+')'" onchange="setBlur(this.value)">
      <span class="muted">Very strict</span>
      <b id="f-sv">${strictName(BLURBELOW)} (blurry below ${BLURBELOW})</b>
    </div>
    <p class="muted small" style="margin:6px 0 0">Slide to the right = stricter: more photos are called blurry, only the really sharp ones stay "Sharp".
      You can also slide it after measuring: the photos are sorted again at once.</p>
    <div class="row" style="flex-wrap:wrap;align-items:center;margin-top:14px;padding-top:12px;border-top:1px solid var(--line)">
      <b>Save the best photos of every animal:</b>
      <input id="f-bestn" type="number" min="1" max="10000" value="${(()=>{try{return +localStorage.getItem('wsBestN')||100}catch(e){return 100}})()}" style="width:80px;font-size:17px;padding:7px;border-radius:8px;border:1px solid #cfc7b5"> per animal
      <button class="btn" onclick="saveBest()">Save to a folder…</button>
      <span id="f-bestst" class="muted"></span>
    </div>
    <p class="muted small" style="margin:6px 0 0">Copies of the sharpest photos (never the blurry ones) go into a folder you choose: Best photos / Mammals / Lion ...
      Only measured photos count - measure <b>All animals</b> first. Your Wildlife Library stays as it is.</p>
    <p class="muted small" style="margin:10px 0 0">Or: in <a href="#" onclick="show('find');return false">Find photos</a>, tick the photos you want and click <b>Check focus</b> in the bar at the bottom.
      Photos measured before are remembered, so a second time is quick.</p></div>
   <div id="fres"></div>`;
  if(FOCUSBUSY) watchFocus(); else if(FOCUS.length) drawFocusResults();
  get('/api/copy_status').then(s=>{if(s.busy) watchCopy()});
}
async function pickFocus(){   /* chose something in the list: show those photos at once (nothing measured yet) */
  if(FOCUSBUSY){toast('Wait until the measuring is finished (or press Stop)');return}
  const items=await focusItems(); if(!items) return;
  FOCUS=items.map(p=>Object.assign({},p,{focus:null,how:''})); FOCUSSHOW=120;
  await loadFocusScores(); drawFocusResults();
}
async function focusChosen(){
  if(FOCUSBUSY) return;
  if(FOCUS.length&&FOCUSKEY===FOCUSWHAT+'|'+FOCUSYEAR){startFocus(FOCUS);return}
  const items=await focusItems(); if(items) startFocus(items);
}
function closeFocus(){FOCUS=[];FOCUSKEY='';FOCUSWHAT='';RESULTS=[];TICKED.clear();drawTickbar();drawFocus()}
function setOrder(best){FOCUSBEST=best;try{localStorage.setItem('wsFocusOrder',best?'best':'worst')}catch(e){} FOCUSSHOW=120;drawFocusResults()}
async function focusItems(){
  const w=$('#f-what').value; FOCUSWHAT=w; FOCUSYEAR=$('#f-year').value;
  if(!w){toast('Choose which photos first');return null}
  const qs=w==='all'?'species=*':w==='check'?'q=check%20me':w.startsWith('sp:')?'species='+encodeURIComponent(w.slice(3)):'sub='+encodeURIComponent(w.slice(4));
  $('#fres').innerHTML='<div class="loading muted">Finding the photos...</div>';
  const r=await get('/api/search?'+qs+'&limit=200000&year='+encodeURIComponent(FOCUSYEAR));
  let items=r.items;
  if(w==='check') items=items.filter(p=>p.kind==='check');
  const sel=$('#f-what'); FOCUSTITLE=sel.options[sel.selectedIndex].text.replace(/ \([\d,\s]+\)$/,'')+(FOCUSYEAR?' · '+FOCUSYEAR:'');
  FOCUSKEY=w+'|'+FOCUSYEAR;
  if(!items.length){FOCUS=[];$('#fres').innerHTML='<p class="big muted">No photos found for that choice.</p>';return null}
  return items;
}
function focusTicked(){   /* from Find photos: the ticked ones */
  const items=RESULTS.filter(p=>TICKED.has(p.id)); if(!items.length) return;
  FOCUSTITLE=`${items.length} ticked photo${items.length===1?'':'s'}`; FOCUSWHAT='';
  TICKED.clear(); drawTickbar(); show('focus'); startFocus(items);
}
async function startFocus(items){
  FOCUS=items.map(p=>Object.assign({},p,{focus:null,how:''})); FOCUSSHOW=120;
  const r=await post('/api/focus_start',{ids:FOCUS.map(p=>p.id)});
  if(r.state==='busy'){alert('The focus of other photos is still being measured. Wait until it is finished (or press Stop), then try again.');}
  if(r.state==='started'){FOCUSBUSY=true; watchFocus()} else {await loadFocusScores(); drawFocusResults()}
}
async function loadFocusScores(){
  const ids=FOCUS.map(p=>p.id), sc={};
  for(let i=0;i<ids.length;i+=2000) Object.assign(sc,await post('/api/focus_scores',{ids:ids.slice(i,i+2000)}));
  FOCUS.forEach(p=>{const s=sc[p.id]; if(s){p.focus=s[0];p.how=s[1];p.box=s[2]||''}});
}
async function watchFocus(){
  if(watchFocus.on) return; watchFocus.on=true;
  try{
    while(true){
      const s=await get('/api/focus_status');
      if(s.state==='done'||s.state==='none'){
        FOCUSBUSY=false; await loadFocusScores();
        if(s.error) alert(s.error);
        if(TAB==='focus') drawFocusResults();
        return;
      }
      if(TAB==='focus'&&$('#fres')){
        const pct=s.total?Math.round(100*s.done/s.total):0;
        const left=Math.max(0,s.total-s.done), mins=Math.ceil(left/2/60);
        const when=mins<2?'about a minute':mins<90?`about ${mins} minutes`:`about ${Math.round(mins/60*10)/10} hours`;
        $('#fres').innerHTML=`<div class="loading"><p class="big">${s.state==='measuring'?`Measuring the focus: ${s.done.toLocaleString()} of ${s.total.toLocaleString()} photos`:'Starting the animal finder...'}</p>
          <div class="bar"><div style="width:${pct}%"></div></div>
          <p class="muted">Still ${when} to go. You can use the other tabs meanwhile, or let it run overnight.<br>
          Photos already measured are remembered: if you stop, the next time it carries on where it stopped.</p>
          <button class="btn warn" onclick="stopFocus()">Stop (keep what is measured)</button></div>`;
      }
      await new Promise(r=>setTimeout(r,1500));
    }
  } finally {watchFocus.on=false}
}
async function stopFocus(){await post('/api/focus_stop'); toast('Stopping after this photo...')}
function setBlur(v){BLURBELOW=+v; try{localStorage.setItem('wsBlur2',BLURBELOW)}catch(e){} if(FOCUS.length&&!FOCUSBUSY) drawFocusResults()}
async function saveBest(){
  const n=Math.max(1,Math.round(+$('#f-bestn').value||100)); try{localStorage.setItem('wsBestN',n)}catch(e){}
  const r=await post('/api/best_start',{n,blur:BLURBELOW});
  if(!r.ok){alert(r.message);return}
  toast('A window comes up to choose the folder (look behind this browser window if you do not see it)...');
  watchCopy();
}
async function watchCopy(){
  if(watchCopy.on) return; watchCopy.on=true; let seen=false;
  try{
    for(let k=0;k<20000;k++){
      await new Promise(r=>setTimeout(r,2000));
      const s=await get('/api/copy_status'); const el=$('#f-bestst');
      if(s.busy){seen=true; if(el) el.innerHTML=`<b>Saving: ${(s.done||0).toLocaleString()} of ${(s.total||0).toLocaleString()} files...</b> You can carry on in the other tabs.`}
      else if(seen){if(el) el.innerHTML='<b style="color:#4f7a28">Saved.</b> A window shows where (it may be behind this browser window).'; return}
      else if(k>90) return;     /* no folder chosen */
    }
  } finally {watchCopy.on=false}
}
function tickBand(bands){RESULTS.forEach((p,i)=>{if(bands.includes(focusBand(p))) TICKED.add(p.id)}); RESULTS.forEach((p,i)=>paintTile(i)); drawTickbar()}
function drawFocusResults(){
  const order=FOCUSBEST?{sharp:0,soft:1,blur:2,none:3}:{blur:0,soft:1,sharp:2,none:3};
  FOCUS.sort((a,b)=>order[focusBand(a)]-order[focusBand(b)]||(FOCUSBEST?(b.focus??-1)-(a.focus??-1):(a.focus??999)-(b.focus??999)));
  const bestN=(()=>{try{return +localStorage.getItem('wsBestN')||100}catch(e){return 100}})();
  RESULTS=FOCUS;                      /* the tick boxes and the big view work on these */
  const n=b=>FOCUS.filter(p=>focusBand(p)===b).length;
  const less=FOCUS.filter(p=>p.how==='whole').length;
  let last=null;
  const tiles=FOCUS.slice(0,FOCUSSHOW).map((p,i)=>{
    const b=focusBand(p), head=b!==last?`<h3 class="gridhead">${BANDNAME[b]} (${n(b).toLocaleString()})</h3>`:''; last=b;
    const line=FOCUSBEST&&i===bestN&&FOCUS[bestN-1]&&focusBand(FOCUS[bestN-1])!=='blur'&&focusBand(FOCUS[bestN-1])!=='none'
      ?`<h3 class="gridhead" style="color:var(--accent);border-top:3px solid var(--accent);padding-top:8px">The best ${bestN} are above this line - these are the photos "Save to a folder" copies</h3>`:'';
    return line+head+`<div class="tile ${TICKED.has(p.id)?'ticked':''}" id="tile${i}" onclick="openView(${i})"><span class="tick" onclick="tick(event,${i})">${TICKED.has(p.id)?'&#10003;':''}</span>
      <span class="fbadge fb-${b}" title="${p.how==='whole'?'No animal found - the whole photo was measured (less exact)':'Focus of the '+(p.how||'animal')}">${p.focus==null?'–':p.focus}${p.how==='whole'?'*':''}</span>
      <img loading="lazy" src="/api/photo/${p.id}?size=thumb" alt=""><div>${both(p.en,p.af)}<br><span class="muted">${p.folder&&p.folder!=String(p.year)?p.year+' &middot; '+esc(p.folder):(p.year||esc(p.name))}</span></div></div>`}).join('');
  const sname=strictName(BLURBELOW);
  const notm=n('none');
  $('#fres').innerHTML=`<div class="row" style="justify-content:space-between;align-items:center;flex-wrap:wrap">
     <p class="big" style="margin:0">${FOCUS.length.toLocaleString()} photos &middot; ${esc(FOCUSTITLE)} <span class="muted small">&middot; ${esc(sname)} (blurry below ${BLURBELOW}, a bit soft below ${BLURBELOW+SOFTBAND})</span></p>
     <button class="btn" onclick="closeFocus()" title="Nothing is deleted or changed">Close these photos</button></div>
   ${notm===FOCUS.length?`<p class="big" style="margin:14px 0">None of these photos is measured yet. Click <b>Measure the focus</b> above (about ${notm<240?'a few minutes':Math.ceil(notm/2/60)+' minutes'}).</p>`:''}
   <div class="row" style="margin:12px 0 4px;align-items:center"><b>Show:</b>
     <button class="btn ${FOCUSBEST?'main':''}" onclick="setOrder(true)">Sharpest first (the best)</button>
     <button class="btn ${FOCUSBEST?'':'main'}" onclick="setOrder(false)">Blurriest first</button></div>
   <div class="stats">
     <div class="stat" style="border-color:#e3b3a7"><b style="color:#b03a24">${n('blur').toLocaleString()}</b>blurry</div>
     <div class="stat"><b style="color:#a2740c">${n('soft').toLocaleString()}</b>a bit soft</div>
     <div class="stat"><b style="color:#4f7a28">${n('sharp').toLocaleString()}</b>sharp</div>
     ${n('none')?`<div class="stat"><b>${n('none').toLocaleString()}</b>not measured</div>`:''}</div>
   <div class="row" style="margin-bottom:6px;flex-wrap:wrap">
     ${n('blur')?`<button class="btn main" onclick="tickBand(['blur'])">Tick all ${n('blur').toLocaleString()} blurry photos</button>`:''}
     ${n('soft')?`<button class="btn" onclick="tickBand(['blur','soft'])">Tick blurry + a bit soft (${(n('blur')+n('soft')).toLocaleString()})</button>`:''}
     ${n('none')&&!FOCUSBUSY?`<button class="btn" onclick="startFocus(FOCUS)">Measure the ${n('none').toLocaleString()} that are not measured yet</button>`:''}</div>
   <p class="muted small">Look at the ticked photos before you delete (click a photo to see it large). Then click <b>Delete</b> in the bar at the bottom - only the copies in your
     Wildlife Library go to the Trash, your original photos are not touched.${less?` &nbsp;* = no animal found, the whole photo was measured (less exact).`:''}</p>
   <div class="grid">${tiles}</div>
   ${FOCUS.length>FOCUSSHOW?`<p style="text-align:center"><button class="btn" id="more" onclick="FOCUSSHOW+=240;drawFocusResults()">Show more (${FOCUSSHOW.toLocaleString()} of ${FOCUS.length.toLocaleString()} shown)</button></p>`:''}`;
  drawTickbar(); autoMore();
}
/* ---------------- years: which folders on the disc are sorted */
async function drawYears(){
  const r=await get('/api/years'); if(TAB!=='years') return;
  const Y=r.years, fmt=n=>n?n.toLocaleString():'–';
  const counting=Y.some(y=>y.count&&y.there&&y.todo==null);
  const tot=k=>Y.reduce((a,y)=>a+(y[k]||0),0);
  $('#main').innerHTML=`<div class="stats">
     <div class="stat"><b>${Y.length}</b>folders sorted from</div>
     <div class="stat"><b>${Y.filter(y=>y.todo===0).length}</b>completely sorted ✓</div>
     <div class="stat"><b>${fmt(tot('animals'))}</b>animal photos</div>
     <div class="stat"><b>${counting?'…':fmt(Y.reduce((a,y)=>a+(y.todo||0),0))}</b>still to sort</div></div>
   ${counting?'<p class="muted">Counting the photos on your disc that are not sorted yet… (this page updates by itself)</p>':''}
   <table><thead><tr><th>Folder on your disc</th><th style="text-align:right">Animals</th><th style="text-align:right">No animal</th><th style="text-align:right">Check me</th><th style="text-align:right">Deleted</th><th style="text-align:right">Still to sort</th><th></th></tr></thead>
   <tbody>${Y.map(y=>`<tr style="cursor:default"><td><b>${esc(y.name)}</b><br><span class="muted small">${esc(y.folder)}</span></td>
     <td class="n">${fmt(y.animals)}</td><td class="n">${fmt(y.noanimal)}</td><td class="n">${fmt(y.check)}</td><td class="n">${fmt(y.deleted)}</td>
     <td class="n">${!y.count?'<span class="muted">–</span>':!y.there?'<span class="muted">disc not connected</span>':y.todo==null?'<span class="muted">counting…</span>':y.todo===0?'0':'<b style="color:var(--warn)">'+y.todo.toLocaleString()+'</b>'}</td>
     <td style="font-size:20px">${y.todo===0?'<span style="color:var(--accent)">✓</span>':''}</td></tr>`).join('')}</tbody></table>
   <p class="muted small">A folder with photos still to sort: drag it onto Wildlife Sorter and choose Carry on - it only sorts the ones that are missing.</p>`;
  if(counting) setTimeout(()=>{if(TAB==='years') drawYears()},4000);
}
/* ---------------- check me */
let CHECKMODE='grid', TAB_BEFORE='';     /* 'grid': all Check me photos small, with tick boxes; 'one': one photo large */
let CHECKSHOW=120;
function drawCheckGrid(){
  let last=null;
  const tiles=CHECK.slice(0,CHECKSHOW).map((p,i)=>{
    const g=p.guesses&&p.guesses[0]; const name=g?both(g.en,g.af):both(p.en,p.af);
    const head=(g&&g.en)!==last?`<h3 class="gridhead">AI's best guess: ${name}</h3>`:''; last=g&&g.en;
    return head+`<div class="tile ${TICKED.has(p.id)?'ticked':''}" id="tile${i}" onclick="CI=${i};CHECKMODE='one';drawCheck()"><span class="tick" onclick="tick(event,${i})">${TICKED.has(p.id)?'&#10003;':''}</span><img loading="lazy" src="/api/photo/${p.id}?size=thumb" alt=""><div>${name}${g&&g.pct?' <span class="muted">'+g.pct+'</span>':''}<br><span class="muted">${p.folder&&p.folder!=String(p.year)?p.year+' &middot; '+esc(p.folder):(p.year||esc(p.name))}</span></div></div>`}).join('');
  $('#main').innerHTML=`<p class="big">${CHECK.length.toLocaleString()} photos to check</p>
   <p class="muted small">Tick the photos of the same animal (click the square; hold Shift to tick a whole row), then type the animal in the bar at the bottom. Click a photo to see it large. <a href="#" onclick="tickAll();return false">Tick all shown</a></p>
   <div class="row" style="margin-bottom:12px"><button class="btn" onclick="recheck()">Let the AI look again at all ${CHECK.length} Check me photos</button>
     <button class="btn warn" onclick="delAllCheck()">Delete all ${CHECK.length} Check me photos that are left</button></div>
   <div class="grid">${tiles}</div>
   ${CHECK.length>CHECKSHOW?`<p style="text-align:center"><button class="btn" onclick="CHECKSHOW+=120;drawCheckGrid()">Show more (${Math.min(CHECKSHOW,CHECK.length)} of ${CHECK.length.toLocaleString()} shown)</button></p>`:''}`;
  drawTickbar();
}
function drawCheck(){
  if(!CHECK.length){$('#main').innerHTML='<div class="loading"><h2>Nothing to check</h2><p class="muted big">All the "Check me" photos have been sorted out.</p></div>';return}
  if(CHECKMODE==='grid'){drawCheckGrid();return}
  if(CI>=CHECK.length) CI=0;
  const p=CHECK[CI];
  const g=p.guesses.map((x,i)=>`<button class="guess" onclick="moveCheck('${esc(x.en).replace(/'/g,"\\'")}')"><span class="key">${i+1}</span><span>${both(x.en,x.af)}</span><span class="pct">${x.pct}</span></button>`).join('');
  $('#main').innerHTML=`<div class="check">
   <div class="photo"><img src="/api/photo/${p.id}?size=big" alt=""></div>
   <div class="panel">
     <div class="muted small">Photo ${CI+1} of ${CHECK.length}${p.folder?' &middot; from '+esc(p.folder):''}</div>
     <h2>Which animal is this?</h2>
     <div class="muted small" style="margin-bottom:6px">The program's best guesses - click the right one:</div>
     ${g}
     <div style="margin-top:14px" class="small muted">Another animal? Type the name (English or Afrikaans):</div>
     <div class="row"><input type="text" id="other" list="animals" placeholder="e.g. Luiperd" onkeydown="if(event.key==='Enter')moveOther()"><button class="btn main" onclick="moveOther()">Put it there</button></div>
     <hr>
     <div class="row"><button class="btn" onclick="moveCheck('people')">People</button><button class="btn" onclick="moveCheck('noanimal')">No animal in this photo</button></div>
     <div class="row">${catSelect('checkCat')}</div>
     <div class="row"><button class="btn main" onclick="CHECKMODE='grid';drawCheck()">&larr; All Check me photos (tick many)</button></div>
     <div class="row"><button class="btn" onclick="CI++;drawCheck()">Skip for now  &rarr;</button>
       <button class="btn" onclick="CI=(CI-1+CHECK.length)%CHECK.length;drawCheck()">&larr; Back</button></div>
     <div class="row"><button class="btn warn" onclick="delCheck()">Delete this copy</button></div>
     <hr>
     <div class="row"><button class="btn warn" onclick="delAllCheck()" title="When you have worked through them: the rest is rubbish">Delete all ${CHECK.length} Check me photos that are left</button></div>
     <div class="row"><button class="btn" onclick="recheck()" title="The AI looks again at all the Check me photos (not the others)">Let the AI look again at all ${CHECK.length} Check me photos</button></div>
     <p class="muted small" style="margin-top:16px">${esc(p.name)}${p.raw.length?' <span class="tag">+'+p.raw.join(', ')+'</span>':''}<br>
     Keys: <b>1</b> <b>2</b> <b>3</b> pick a guess &middot; <b>&rarr;</b> skip &middot; <b>&larr;</b> back</p>
   </div></div>`;
  if(CHECK[CI+1]){const im=new Image(); im.src=`/api/photo/${CHECK[CI+1].id}?size=big`}
}
async function checkCat(v){const t=await catTarget(v); if(t) moveCheck(t)}
async function viewCat(v){const t=await catTarget(v); if(t) fixView(t)}
async function moveCheck(target){
  const p=CHECK[CI]; const r=await post('/api/move',{id:p.id,target});
  if(!r.ok){alert(r.message);return}
  toast(r.message); CHECK.splice(CI,1); show('check');
}
function moveOther(){
  const v=$('#other').value.trim();
  if(!v){toast('Type the name of the animal first');return}
  const c=catOf(v); if(c) return moveCheck(c);
  const l=labelFromInput(v);
  if(!l){askNew(v,lab=>moveCheck(lab.en));return}
  moveCheck(l.en);
}
function askNew(typed,then){
  const groups=['Mammals','Birds','Reptiles','Frogs','Insects and Spiders'];
  const d=document.createElement('div'); d.id='newanimal';
  d.innerHTML=`<div class="modal"><h2>"${esc(typed)}" is not in the animal list yet</h2>
   <p class="muted">Add it as a new animal? It gets its own folder, and from now on the program also looks for it when sorting.</p>
   <label>English name<input type="text" id="na-en" value="${esc(typed)}"></label>
   <label>Afrikaans name<input type="text" id="na-af" placeholder="e.g. Takslang"></label>
   <label>Scientific name (if you know it)<input type="text" id="na-sci" placeholder="e.g. Thelotornis capensis"></label>
   <label>Group<select id="na-group">${groups.map(g=>`<option>${g}</option>`).join('')}</select></label>
   <div class="row" style="margin-top:16px"><button class="btn main" id="na-ok">Add this animal and put the photo there</button><button class="btn" id="na-cancel">Cancel</button></div>
   <p class="muted small">Or press Cancel and pick a name from the list that appears while you type.</p></div>`;
  document.body.appendChild(d); $('#na-en').focus();
  $('#na-cancel').onclick=()=>d.remove();
  $('#na-ok').onclick=async()=>{
    const r=await post('/api/addanimal',{en:$('#na-en').value,af:$('#na-af').value,sci:$('#na-sci').value,group:$('#na-group').value});
    if(!r.ok){alert(r.message);return}
    d.remove();
    if(!LABELS.find(x=>x.en===r.label.en)){LABELS.push(r.label);LABELS.sort((a,b)=>a.en.localeCompare(b.en));
      $('#animals').innerHTML=LABELS.map(l=>`<option value="${esc(l.en+(l.af?' – '+l.af:''))}">`).join('')}
    then(r.label);
  };
}
async function delAllCheck(){
  if(!confirm('Put ALL '+CHECK.length+' photos that are still in Check me in the Trash?\n\n'
    +'Only the copies in your Wildlife Library - your original photos are not touched.\n'
    +'Sorting those folders again will not bring them back.')) return;
  if(!confirm('Sure? '+CHECK.length+' Check me photos go to the Trash.')) return;
  $('#main').innerHTML='<div class="loading big">Putting the Check me photos in the Trash...</div>';
  const r=await post('/api/delete_all_check');
  alert(r.message); await refresh();
}
async function delCheck(){
  if(!confirm('Put this copy in the Trash?\n\nYour original photo is not touched.'))return;
  const r=await post('/api/delete',{id:CHECK[CI].id}); if(!r.ok){alert(r.message);return}
  toast(r.message); CHECK.splice(CI,1); show('check');
}
/* ---------------- find */
let LASTQ='', LASTSP='';
function drawFind(){
  $('#main').innerHTML=`<div class="searchbar"><input type="search" id="q" placeholder="Type an animal (English or Afrikaans), a year, or a folder name - e.g. luiperd 2009" value="${esc(LASTQ)}" onkeydown="if(event.key==='Enter')doSearch()"><button class="btn main" onclick="doSearch()">Find</button></div>
  <div id="res">${LASTSP||LASTQ||LASTSUB?'':'<p class="muted big">Examples: <a href="#" onclick="setQ(\'leopard\')">leopard</a> &middot; <a href="#" onclick="setQ(\'spookvoel\')">spookvoël</a> &middot; <a href="#" onclick="setQ(\'nossob\')">nossob</a> &middot; <a href="#" onclick="setQ(\'2009 lion\')">2009 lion</a> &middot; <a href="#" onclick="setQ(\'check me\')">check me</a> &middot; <a href="#" onclick="findOther(\'People\');return false">people</a></p>'}</div>`;
  $('#q').focus();
  if(LASTSP||LASTQ||LASTSUB) runSearch(0);
}
function setQ(q){$('#q').value=q;doSearch();return false}
function setQCheck(){LASTQ='check me';LASTSP='';LASTSUB='';TICKED.clear();show('find')}
function doSearch(){LASTQ=$('#q').value.trim();LASTSP='';LASTSUB='';TICKED.clear();drawTickbar();runSearch(0)}
function findSpecies(en){LASTSP=en;LASTQ='';LASTSUB='';TICKED.clear();drawTickbar();show('find')}
async function newCatChip(){const t=await catTarget('new'); if(t){SPECIES=null;drawSpecies()}}
function topCats(others){   /* 'Kleinkinders - Tivan' counted under 'Kleinkinders' (the names show inside it) */
  const out={};
  for(const [k,n] of Object.entries(others)){
    const head=k.split(' - ')[0], top=k.includes(' - ')&&(head in others||CATS.includes(head))?head:k;
    out[top]=(out[top]||0)+n;
  }
  return out;
}
function namesBar(){   /* inside a category: its names as buttons */
  if(!LASTSUB||!CATS.includes(LASTSUB)) return '';
  const head=LASTSUB.split(' - ')[0], others=(SPECIES&&SPECIES.others)||{};
  const names=CATS.filter(c=>c.startsWith(head+' - '));
  const chip=(sub,label)=>`<span class="chip ${sub===LASTSUB?'on':''}" onclick="findOther('${esc(sub).replace(/'/g,"\\'")}')">${esc(label)}${sub in others?' ('+others[sub].toLocaleString()+')':''}</span>`;
  return `<div class="sortbar noprint" style="margin-top:6px">${chip(head, head+' (no name yet)')}${names.map(c=>chip(c,c.slice(head.length+3))).join('')}
    <span class="chip" onclick="addNameChip('${esc(head).replace(/'/g,"\\'")}')">+ Add a name</span></div>`;
}
async function addNameChip(head){
  let n=prompt(`Name to add under ${head} (for example: Tivan):`); if(!n||!n.trim()) return;
  n=n.trim(); const r=await post('/api/addcategory',{name:head+' - '+n.charAt(0).toUpperCase()+n.slice(1)});
  if(!r.ok){alert(r.message);return}
  CATS=await get('/api/categories'); SPECIES=null; try{SPECIES=await get('/api/species')}catch(e){}
  runSearch(0); toast(`${r.name} added - tick photos and choose it in the bar at the bottom`);
}
async function removeCat(){
  const name=LASTSUB, head=name.split(' - ')[0], isName=name.includes(' - ')&&CATS.includes(head);
  if(!confirm(isName?`Remove the name "${name.slice(head.length+3)}"?\n\nNo photos are lost: its photos go back to "${head}" (no name yet).`
                    :`Remove the category "${name}"?`)) return;
  const r=await post('/api/removecategory',{name}); if(!r.ok){alert(r.message);return}
  CATS=await get('/api/categories'); SPECIES=null; await ensureSpecies();
  toast(isName?`Removed - the photos are back in ${head}`:`"${name}" removed`);
  if(isName){LASTSUB=head; runSearch(0)} else show('species');
}
async function renameCat(){
  const old=LASTSUB, n=prompt(`New name for "${old}":`, old); if(!n||!n.trim()||n.trim()===old) return;
  toast('Renaming...');
  const r=await post('/api/renamecategory',{old,new:n.trim()}); if(!r.ok){alert(r.message);return}
  toast(`"${old}" is now "${r.name}"`);
  CATS=await get('/api/categories'); SPECIES=null; LASTSUB=r.name; runSearch(0);
}
async function ensureSpecies(){if(!SPECIES){try{SPECIES=await get('/api/species')}catch(e){}}}
async function findOther(sub){await ensureSpecies();LASTSUB=sub;LASTSP='';LASTQ='';TICKED.clear();drawTickbar();show('find')}
async function runSearch(offset){
  const r=await get(`/api/search?q=${encodeURIComponent(LASTQ)}&species=${encodeURIComponent(LASTSP)}&sub=${encodeURIComponent(LASTSUB)}&offset=${offset}`);
  if(!offset) RESULTS=[];
  RESULTS=RESULTS.concat(r.items);
  const title=LASTSUB?esc(LASTSUB):LASTSP?(()=>{const l=LABELS.find(x=>x.en===LASTSP);return both(LASTSP,l&&l.af)})():`"${esc(LASTQ)}"`;
  $('#res').innerHTML=`<p class="big">${r.total.toLocaleString()} photo${r.total===1?'':'s'} &middot; ${title}
     ${LASTSUB&&CATS.includes(LASTSUB)?`<button class="btn" style="margin-left:12px" onclick="renameCat()">Rename</button><button class="btn warn" style="margin-left:8px" onclick="removeCat()">Remove</button>`:''}</p>
   ${namesBar()}
   <p class="muted small noprint">Tick the photos that are in the wrong place (click the square; hold Shift to tick a whole row of photos), then choose where they must go. <a href="#" onclick="tickAll();return false">Tick all ${RESULTS.length} shown</a></p>
   <div class="grid">${RESULTS.map((p,i)=>`<div class="tile ${TICKED.has(p.id)?'ticked':''}" id="tile${i}" onclick="openView(${i})"><span class="tick" onclick="tick(event,${i})">${TICKED.has(p.id)?'&#10003;':''}</span><img loading="lazy" src="/api/photo/${p.id}?size=thumb" alt=""><div>${both(p.en,p.af)}${p.kind==='check'?'<span class="tag">check</span>':''}<br><span class="muted">${p.folder&&p.folder!=String(p.year)?p.year+' &middot; '+esc(p.folder):(p.year||esc(p.name))}</span></div></div>`).join('')}</div>
   ${RESULTS.length<r.total?`<p style="text-align:center"><button class="btn" id="more" onclick="runSearch(${RESULTS.length})">Show more (${RESULTS.length.toLocaleString()} of ${r.total.toLocaleString()} shown)</button></p>`:(r.total>120?`<p class="muted" style="text-align:center">All ${r.total.toLocaleString()} photos shown.</p>`:'')}`;
  autoMore();
}
function openView(i){VI=i;drawView()}
let MOREOBS=null;
function autoMore(){   /* scrolling to the bottom loads the next photos by itself */
  if(MOREOBS) MOREOBS.disconnect();
  const b=$('#more'); if(!b||!('IntersectionObserver' in window)) return;
  MOREOBS=new IntersectionObserver(es=>{if(es.some(e=>e.isIntersecting)&&!b.disabled){const go=b.onclick;b.disabled=true;b.textContent='Loading more...';if(go)go.call(b)}},{rootMargin:'400px'});
  MOREOBS.observe(b);
}
/* ---------------- tick many photos, move them in one go */
function catSelect(fn){   /* a drop-down with Willie's own categories */
  return `<select class="catsel" onchange="if(this.value){const v=this.value;this.value='';${fn}(v)}"><option value="">Other: choose…</option>${CATS.map(c=>`<option value="other:${esc(c)}">${esc(c)}</option>`).join('')}<option value="newgc">+ Add a name under ${esc(gcBase())}…</option><option value="new">+ New category…</option></select>`;
}
function gcBase(){   /* the category to put a name under: the one being looked at (Kleinkinders), else
                       'Grandchildren' or what Willie renamed it to */
  if(TAB==='find'&&LASTSUB&&CATS.includes(LASTSUB)) return LASTSUB.split(' - ')[0];
  if(CATS.includes('Grandchildren')) return 'Grandchildren';
  const h=CATS.find(c=>!c.includes(' - ')&&CATS.some(d=>d.startsWith(c+' - ')));
  return h||'Grandchildren';
}
async function catTarget(v){   /* 'new' / 'newgc' -> ask a name; -> 'other:<name>' or null */
  if(v!=='new'&&v!=='newgc') return v;
  let n=prompt(v==='newgc'?"The grandchild's name (for example: Anna):":'Name of the new category (for example: Family, Namakwa Flowers):'); if(!n||!n.trim()) return null;
  n=n.trim(); if(v==='newgc') n=gcBase()+' - '+n.charAt(0).toUpperCase()+n.slice(1);
  const r=await post('/api/addcategory',{name:n}); if(!r.ok){alert(r.message);return null}
  try{CATS=await get('/api/categories')}catch(e){if(!CATS.includes(r.name)) CATS.push(r.name)} SPECIES=null;
  return 'other:'+r.name;
}
function catOf(v){const c=CATS.find(c=>c.toLowerCase()===v.trim().toLowerCase()); return c?'other:'+c:null}
let TICKED=new Set(), LASTTICK=null;
const TL=()=>TAB==='check'?CHECK:RESULTS;   /* the photos shown with tick boxes */
function tick(ev,i){
  ev.stopPropagation();
  const L=TL(), id=L[i].id, on=!TICKED.has(id);
  if(ev.shiftKey&&LASTTICK!==null){const a=Math.min(LASTTICK,i),b=Math.max(LASTTICK,i);for(let k=a;k<=b;k++){on?TICKED.add(L[k].id):TICKED.delete(L[k].id);paintTile(k)}}
  else{on?TICKED.add(id):TICKED.delete(id);paintTile(i)}
  LASTTICK=i; drawTickbar();
}
function paintTile(i){const t=$('#tile'+i); if(!t)return; const on=TICKED.has(TL()[i].id); t.classList.toggle('ticked',on); t.querySelector('.tick').innerHTML=on?'&#10003;':''}
function tickAll(){TL().forEach((p,i)=>{if($('#tile'+i)){TICKED.add(p.id);paintTile(i)}});drawTickbar()}
function untickAll(){TICKED.clear();TL().forEach((p,i)=>paintTile(i));drawTickbar()}
function drawTickbar(){
  let bar=$('#tickbar');
  if(!TICKED.size){if(bar)bar.remove();document.body.classList.remove('ticking');return}
  if(!bar){bar=document.createElement('div');bar.id='tickbar';document.body.appendChild(bar);document.body.classList.add('ticking');
    bar.innerHTML=`<b id="tb-n"></b><span>Move them to:</span>
     <input type="text" id="tb-to" list="animals" placeholder="type the animal or a category" onkeydown="if(event.key==='Enter')moveTicked()">
     <button class="btn" onclick="moveTicked()">Move</button>
     <button class="btn" onclick="moveTicked('people')">People</button>
     <button class="btn" onclick="moveTicked('noanimal')">No animal</button>
     ${catSelect('tickCat')}
     <button class="btn warn" onclick="moveTicked('trash')">Delete</button>
     <button class="btn plain" id="tb-focus" onclick="focusTicked()" title="Measure if the animal is sharp in the ticked photos">Check focus</button>
     <button class="btn plain" onclick="untickAll()">Untick all</button>`}
  $('#tb-focus').style.display=TAB==='find'?'':'none';
  $('#tb-n').textContent=`${TICKED.size} photo${TICKED.size===1?'':'s'} ticked.`;
}
async function tickCat(v){const t=await catTarget(v); if(t) moveTicked(t)}
async function moveTicked(target){
  let name;
  if(!target){const v=$('#tb-to').value.trim(); if(!v){toast('Type the name of the animal first');return}
    const c=catOf(v); if(c) return moveTicked(c);
    const l=labelFromInput(v); if(!l){askNew(v,lab=>moveTicked(lab.en));return} target=l.en; name=both(l.en,l.af)}
  if(target.startsWith('other:')) name=esc(target.slice(6));
  const n=TICKED.size;
  if(target==='trash'&&!confirm(`Put these ${n} copies in the Trash?\n\nYour original photos are not touched.`))return;
  if(target==='noanimal') name='No animal'; if(target==='people') name='People';
  $('#tb-n').textContent=`Moving ${n} photos...`;
  const ids=[...TICKED];
  const r=await post('/api/move_many',{ids,target});
  if(!r.ok){alert(r.message||'Nothing could be moved.');return}
  toast(target==='trash'?`${r.done} photos put in the Trash`:`${r.done} photos moved to ${name.replace(/<[^>]+>/g,'')}`+(r.failed?` (${r.failed} could not)`:''));
  TICKED.clear(); drawTickbar();
  try{CHECK=await get('/api/check'); $('#t-check').textContent=`Check me (${CHECK.length})`}catch(e){}
  if(TAB==='focus'&&target==='trash'){const gone=new Set(ids);FOCUS=FOCUS.filter(p=>!gone.has(p.id))}
  SPECIES=null; if(TAB==='check') drawCheck(); else if(TAB==='focus') drawFocusResults(); else runSearch(0);
}
let CLOSEUP=true;   /* Focus tab: the big view shows the part that was measured */
function closeView(){VI=-1;$('#view').classList.remove('show')}
function drawView(){
  const p=RESULTS[VI]; if(!p){closeView();return}
  const v=$('#view'); v.classList.add('show');
  const close=p.box&&CLOSEUP;
  v.innerHTML=`<div class="pic"><img src="/api/photo/${p.id}?size=big${close?'&box='+encodeURIComponent(p.box):''}" alt=""></div>
  <div class="side">
    <div class="row" style="margin:0 0 16px"><button class="btn" onclick="VI=Math.max(0,VI-1);drawView()">&larr;</button><button class="btn" onclick="VI=Math.min(RESULTS.length-1,VI+1);drawView()">&rarr;</button><span class="muted" style="align-self:center">${VI+1} of ${RESULTS.length}</span><button class="btn" style="margin-left:auto" onclick="closeView()">Close &times;</button></div>
    <h2>${both(p.en,p.af)}</h2>
    ${p.box?`<div class="row" style="margin:0 0 10px"><button class="btn ${CLOSEUP?'main':''}" onclick="CLOSEUP=true;drawView()">Close-up of the ${p.how==='person'?'person':'animal'}</button><button class="btn ${CLOSEUP?'':'main'}" onclick="CLOSEUP=false;drawView()">Whole photo</button></div>`:''}
    ${p.focus!=null?`<p><span class="fbadge fb-${focusBand(p)}" style="position:static;display:inline-block">${BANDNAME[focusBand(p)]} &middot; focus ${p.focus}</span>${p.how==='whole'?' <span class="muted small">(no animal found - whole photo measured)</span>':''}</p>`:''}
    <p class="muted">${esc(p.group)}${p.kind==='check'?' &middot; in Check me':''}<br>${p.year}${p.folder&&p.folder!=String(p.year)?' &middot; from folder '+esc(p.folder):''}<br>${esc(p.name)}${p.raw.length?' (+'+p.raw.join(', ')+')':''}</p>
    <div class="row"><button class="btn" onclick="post('/api/reveal',{id:${p.id}})">Show in Finder</button><button class="btn" onclick="post('/api/open',{id:${p.id}})">Open</button></div>
    <hr>
    <div class="small muted">Wrong animal? Type the right one:</div>
    <div class="row"><input type="text" id="fix" list="animals" placeholder="e.g. Rooikat" onkeydown="if(event.key==='Enter')fixView()"><button class="btn main" onclick="fixView()">Move</button></div>
    <div class="row"><button class="btn" onclick="fixView('people')">People</button><button class="btn" onclick="fixView('noanimal')">No animal in this photo</button></div>
    <div class="row">${catSelect('viewCat')}</div>
    <div class="row" style="margin-top:22px"><button class="btn warn" onclick="delView()">Delete this copy</button></div>
  </div>`;
}
async function fixView(target){
  const p=RESULTS[VI];
  if(!target){const v=$('#fix').value.trim(); if(!v){toast('Type the name of the animal first');return}
    const c=catOf(v); if(c) return fixView(c);
    const l=labelFromInput(v); if(!l){askNew(v,lab=>fixView(lab.en));return} target=l.en}
  const r=await post('/api/move',{id:p.id,target}); if(!r.ok){alert(r.message);return}
  toast(r.message);
  const l=LABELS.find(x=>x.en===target);
  if(l){p.en=l.en;p.af=l.af;p.group=l.group;p.kind='sorted'} else {p.en=target==='people'?'People':target.startsWith('other:')?target.slice(6):'No animal found';p.af='';p.group='_No animal';p.kind='noanimal'}
  CHECK=CHECK.filter(c=>c.id!==p.id); $('#t-check').textContent=`Check me (${CHECK.length})`;
  drawView();
}
async function delView(){
  if(!confirm('Put this copy in the Trash?\n\nYour original photo is not touched.'))return;
  const p=RESULTS[VI]; const r=await post('/api/delete',{id:p.id}); if(!r.ok){alert(r.message);return}
  toast(r.message); RESULTS.splice(VI,1); CHECK=CHECK.filter(c=>c.id!==p.id);
  if(!RESULTS.length){closeView()} else {VI=Math.min(VI,RESULTS.length-1);drawView()}
  if(MAIN==='sort'){SHOWCASE=SHOWCASE.filter(x=>RESULTS.includes(x));drawSort()} else if(TAB==='focus') drawFocusResults(); else runSearchKeep();
}
function runSearchKeep(){const n=RESULTS.length; if($('#res')) runSearch(0)}
/* ---------------- species list */
async function drawSpecies(){
  $('#main').innerHTML='<div class="loading muted">Counting...</div>';
  SPECIES=await get('/api/species'); drawSpeciesTable();
}
function setSort(k){SORT=k;try{localStorage.setItem('wsSort',k)}catch(e){};drawSpeciesTable()}
function isSpecies(s){return (s.sci||'').trim().split(/\s+/).length>=2}   /* "Bat" (Chiroptera) is a group, not one species */
function drawSpeciesTable(){
  const groups=[...new Set(SPECIES.species.map(s=>s.group))].sort();
  const count=g=>SPECIES.species.filter(s=>isSpecies(s)&&(!g||s.group===g)).length;
  let rows=SPECIES.species.filter(s=>!GROUP||s.group===GROUP);
  const cmp={n:(a,b)=>b.n-a.n||a.en.localeCompare(b.en),en:(a,b)=>a.en.localeCompare(b.en,'en',{sensitivity:'base'}),af:(a,b)=>(a.af||a.en).localeCompare(b.af||b.en,'af',{sensitivity:'base'}),first:(a,b)=>(a.first||9999)-(b.first||9999),group:(a,b)=>a.group.localeCompare(b.group)||a.en.localeCompare(b.en)}[SORT];
  rows.sort(cmp);
  let k=0; const num=rows.map(s=>isSpecies(s)?++k:null);
  const general=rows.some(s=>!isSpecies(s));
  $('#main').innerHTML=`<div class="stats">
    <div class="stat"><b>${count('')}</b>species photographed</div>
    <div class="stat" style="cursor:pointer" onclick="GROUP='Birds';drawSpeciesTable()"><b>${count('Birds')}</b>bird species</div>
    <div class="stat" style="cursor:pointer" onclick="GROUP='Mammals';drawSpeciesTable()"><b>${count('Mammals')}</b>mammal species</div>
    <div class="stat"><b>${SPECIES.photos.toLocaleString()}</b>sorted photos</div>
    <div class="stat noprint" style="cursor:pointer" onclick="show('check')"><b>${SPECIES.check.toLocaleString()}</b>to check</div></div>
   ${Object.keys(SPECIES.others||{}).length?`<div class="sortbar noprint">My categories &amp; other photos: ${Object.entries(topCats(SPECIES.others)).sort((a,b)=>{const ia=CATS.indexOf(a[0]),ib=CATS.indexOf(b[0]);return (ia<0)-(ib<0)||(ia>=0?ia-ib:b[1]-a[1])}).map(([k,n])=>`<span class="chip" onclick="findOther('${esc(k).replace(/'/g,"\\'")}')">${esc(k)} (${n.toLocaleString()})</span>`).join('')}<span class="chip" onclick="newCatChip()">+ New category</span></div>`:''}
   <div class="groupchips noprint"><span class="chip ${GROUP?'':'on'}" onclick="GROUP='';drawSpeciesTable()">All (${count('')})</span>${groups.map(g=>`<span class="chip ${g===GROUP?'on':''}" onclick="GROUP='${esc(g)}';drawSpeciesTable()">${esc(g)} (${count(g)})</span>`).join('')}
     <button class="btn" style="margin-left:auto" onclick="window.print()">Print this list</button></div>
   <div class="sortbar noprint">Sort: ${[['en','A–Z English'],['af','A–Z Afrikaans'],['n','Most photos'],['first','First year']].map(([k,t])=>`<span class="chip ${SORT===k?'on':''}" onclick="setSort('${k}')">${t}</span>`).join('')}</div>
   <h2 class="printonly">${GROUP?esc(GROUP)+': '+count(GROUP)+' species':'My species list: '+count('')+' species'}</h2>
   <table><thead><tr><th style="text-align:right;width:56px">No.</th><th onclick="setSort('en')">English</th><th onclick="setSort('af')">Afrikaans</th><th>Scientific name</th><th onclick="setSort('group')">Group</th><th onclick="setSort('first')">Years</th><th onclick="setSort('n')" style="text-align:right">Photos</th></tr></thead>
   <tbody>${rows.map((s,i)=>`<tr onclick="findSpecies('${esc(s.en).replace(/'/g,"\\'")}')"><td class="n muted">${num[i]??'–'}</td><td>${esc(s.en)}</td><td>${esc(s.af)}</td><td class="sci">${esc(s.sci)}</td><td>${esc(s.group)}</td><td>${s.first?(s.first===s.last?s.first:s.first+' – '+s.last):''}</td><td class="n">${s.n.toLocaleString()}</td></tr>`).join('')}</tbody></table>
   <p class="muted small">${general?'– = a general name (like Bat or Spider), not counted as a species. ':''}Click a column title to sort; click an animal to see its photos.</p>`;
}
/* ---------------- general */
async function refresh(){await post('/api/refresh');await new Promise(r=>setTimeout(r,300));await waitReady();CHECK=await get('/api/check');CI=0;RESULTS=[];show(TAB);toast('Library read again')}
async function goHome(){await post('/api/home');document.body.innerHTML='<div class="loading big">The Wildlife Sorter start screen is open.<br><span class="muted">You can close this browser tab.</span></div>';post('/api/quit')}
async function exportCopy(){
  await post('/api/export');
  toast('Wildlife Sorter asks where the copy must go - look for its window');
}
async function changePlace(){
  if(!confirm('Move your sorted photos to another disc?\n\nThis window closes, and Wildlife Sorter asks you where they must go.')) return;
  await post('/api/change_place');document.body.innerHTML='<div class="loading big">Wildlife Sorter is asking where your sorted photos must go.<br><span class="muted">You can close this browser tab.</span></div>';
}
let STOPPING=false;
async function stopRecheck(){
  if(!confirm('Stop the AI looking again?\n\nNothing is lost: photos already moved stay moved, the rest stay in Check me. What it learnt from your photos so far is kept.')) return;
  STOPPING=true; await post('/api/recheck_stop');
}
async function quit(){await post('/api/quit');document.body.innerHTML='<div class="loading big">The Wildlife Library window is closed. You can close this browser tab.</div>'}
document.addEventListener('keydown',e=>{
  if(['INPUT','SELECT'].includes(e.target.tagName)||$('#newanimal')) return;
  if($('#view').classList.contains('show')){
    if(e.key==='Escape') closeView();
    if(e.key==='ArrowRight'){VI=Math.min(RESULTS.length-1,VI+1);drawView()}
    if(e.key==='ArrowLeft'){VI=Math.max(0,VI-1);drawView()}
    return;
  }
  if(TAB==='check'&&CHECK.length&&CHECKMODE==='one'){
    const p=CHECK[CI];
    if(['1','2','3'].includes(e.key)&&p.guesses[+e.key-1]) moveCheck(p.guesses[+e.key-1].en);
    if(e.key==='ArrowRight'){CI++;drawCheck()}
    if(e.key==='ArrowLeft'){CI=(CI-1+CHECK.length)%CHECK.length;drawCheck()}
  }
});
setInterval(()=>fetch('/api/hello').catch(()=>{}),60000);
start();
</script></body></html>
"""



# ----------------------------------------------------------------------------- start screen
MOVE_STATUS = HERE / "_move_status.json"
MOVE_LOCK = HERE / "_moving.lock"
OLD_COPY_NAME = "Wildlife Library (old copy - can be deleted)"


def is_moving():
    """True while the sorted photos are being moved to another disc."""
    import fcntl
    try:
        fh = open(MOVE_LOCK, "a")
    except OSError:
        return False
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(fh, fcntl.LOCK_UN)
        return False
    except OSError:
        return True
    finally:
        fh.close()


def _lock_held(name):
    import fcntl
    try:
        fh = open(HERE / name, "a")
    except OSError:
        return False
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(fh, fcntl.LOCK_UN)
        return False
    except OSError:
        return True
    finally:
        fh.close()


def start_home_in_background(what="home"):
    out = open(HERE / "_home_output.txt", "a")
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--home", what], cwd=str(HERE),
                     stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                     start_new_session=True)


def _choose_folders(prompt, multiple=True):
    script = ('set picked to choose folder with prompt ' + _q(prompt) +
              (' with multiple selections allowed' if multiple else '') + '\n'
              'if class of picked is not list then set picked to {picked}\n'
              'set out to ""\nrepeat with f in picked\nset out to out & POSIX path of f & linefeed\nend repeat\n'
              'return out')
    ok, out = _osa(script)
    if not ok:
        return []
    return [ln.rstrip("/") or "/" for ln in out.splitlines() if ln.strip()]


def _place_text(lib):
    if not lib:
        return "There are no sorted photos yet."
    where = f'the external disc "{_drive_of(lib)}"' if _drive_of(lib) else "this Mac"
    if not Path(lib).is_dir():
        return f"Your sorted photos are kept on {where} - but it is not connected now."
    return f"Your sorted photos are kept on {where}:\n{lib}"


def _busy_window():
    """Sorting is busy: how far, Stop, or the start screen. Returns 'home' or None."""
    st = _read_status(str(HERE / "_run_status.txt")).split()
    msg = "Wildlife Sorter is busy."
    if len(st) >= 3 and st[0] == "RUN":
        msg = f"Wildlife Sorter is sorting:\n\n{st[1]} of {st[2]} photos done."
        if len(st) >= 5:
            msg += f"\nAbout {st[3]} {st[4]} left."
    elif st and st[0] == "LOADING":
        msg = "Wildlife Sorter is starting the AI..."
    elif st and st[0] == "FINDING":
        msg = "Wildlife Sorter is looking for photos..."
    msg += "\n\nYou can carry on working, and drop more folders on Wildlife Sorter any time."
    b = ask(msg, ["Stop sorting", "Start screen", "OK"], "OK", "OK")
    if b == "Stop sorting":
        if ask("Stop sorting?\n\nNothing is lost - sort the folders again later and it carries on "
               "where it stopped.", ["Keep sorting", "Stop"], "Keep sorting", "Keep sorting") == "Stop":
            subprocess.run(["pkill", "-TERM", "-f", "wildlife_sorter[.]py --app2"])
        return None
    return "home" if b == "Start screen" else None


def _sorting_running():
    r = subprocess.run(["pgrep", "-f", "wildlife_sorter[.]py --app2"], capture_output=True)
    return r.returncode == 0


def _start_sorting(folders):
    status = str(HERE / "_run_status.txt")
    out = HERE / "_program_output.txt"
    if not _sorting_running():
        try:
            os.remove(status)
        except OSError:
            pass
        out.write_text("")
    fh = open(out, "a")
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--app2", status] + folders,
                     cwd=str(HERE), stdin=subprocess.DEVNULL, stdout=fh, stderr=subprocess.STDOUT,
                     start_new_session=True)


def _move_window():
    try:
        st = json.loads(MOVE_STATUS.read_text())
    except Exception:
        st = {}
    msg = "Your sorted photos are being moved to another disc."
    if st.get("total"):
        msg += f"\n\n{st.get('done', 0):,} of {st['total']:,} files copied."
    if st.get("to"):
        msg += f"\n\nTo: {st['to']}"
    msg += ("\n\nKeep both discs connected. You can carry on working - a window comes up when it is "
            "finished. Sorting and My sorted photos are back after that.")
    ask(msg, ["OK"], "OK", "OK")


def home_main(what="home"):
    """The start screen: Sort photos, or My sorted photos. The two stay apart."""
    while True:
        if is_moving():
            _move_window()
            return
        if what == "place":
            change_place()
            return
        if _lock_held("_exporting.lock"):
            _export_window()
            return
        if what == "export":
            export_flow()
            return
        if what == "best":
            best_flow()
            return
        if what in ("home", "home-now"):
            start_viewer_in_background()        # the main page: 1. Sort the photos  2. Sorted Photos
            return
        what = "home"
        settings = _load_settings()
        lib = settings.get("library")
        b = ask("What would you like to do?\n\n" + _place_text(lib) +
                ("\n\n(Sorting is busy - new folders join the list.)" if _sorting_running() else ""),
                ["Close", "My sorted photos", "Sort photos"], "Sort photos", "Close")
        if b == "Sort photos":
            folders = _choose_folders("Choose the folder(s) of photos to sort")
            if folders:
                _start_sorting(folders)
            return
        if b == "My sorted photos":
            if lib and Path(lib).is_dir():
                start_viewer_in_background()
                return
            tell(_place_text(lib) if lib else
                 "There are no sorted photos yet.\n\nChoose Sort photos first - the Wildlife Library "
                 "is made then.")
            continue
        return


def _fix_paths(lib, old, new):
    """The lists in the library remember where each photo is: point them to the new place."""
    if Path(new).is_file():                   # one file: exact name
        old, new = str(old) + ",", str(new) + ","
    else:
        old, new = str(old).rstrip("/") + "/", str(new).rstrip("/") + "/"
    for f in list(Path(lib).glob("*.csv")) + list(Path(lib).glob("*.txt")):
        try:
            t = f.read_text(encoding="utf-8")
            if old in t:
                tmp = f.with_name(f.name + ".tmp")
                tmp.write_text(t.replace(old, new), encoding="utf-8")
                os.replace(tmp, f)
        except Exception:
            pass


def _quit_viewer():
    import urllib.request
    for port in range(VIEWER_PORT, VIEWER_PORT + 10):
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{port}/api/quit", data=b"{}",
                                         headers={"X-Wildlife": "1"}, method="POST")
            urllib.request.urlopen(req, timeout=3).read()
        except Exception:
            pass


def _gb(n):
    return f"{n / 1e9:,.1f} GB"


def change_place():
    """Choose where the sorted photos are kept: move them to another disc, or use a library that
    is already there."""
    settings = _load_settings()
    lib = settings.get("library")
    if _sorting_running() or sort_is_busy():
        tell("Wildlife Sorter is sorting right now.\n\nPlease move your sorted photos when the sorting "
             "has finished.")
        return
    if _lock_held("_recheck.lock") or _lock_held("_keywords.lock"):
        tell("Wildlife Sorter is still busy with your sorted photos (looking again, or adding "
             "keywords).\n\nPlease try again a bit later.")
        return
    old = Path(lib) if lib else None
    if old is None or not old.is_dir():
        b = ask(_place_text(lib) + "\n\nChoose a Wildlife Library that is on another disc?",
                ["Cancel", "Choose library"], "Choose library", "Cancel")
        if b == "Choose library":
            _use_existing(old)
        return
    b = ask(_place_text(lib) + "\n\nMove them to another disc?\n\n"
            "(If you already copied the Wildlife Library to the other disc yourself, choose "
            "\"It is already there\".)",
            ["Cancel", "It is already there", "Move them"], "Move them", "Cancel")
    if b == "It is already there":
        _use_existing(old)
        return
    if b != "Move them":
        return
    picked = _choose_folders("Choose the disc (or a folder on it) for your sorted photos", multiple=False)
    if not picked:
        return
    dest = Path(picked[0])
    new = dest if dest.name == "Wildlife Library" else dest / "Wildlife Library"
    try:
        same = new.resolve() == old.resolve() or old.resolve() in new.resolve().parents
    except OSError:
        same = False
    if same:
        tell("That is where your sorted photos are already. Please choose another disc.")
        return
    if (new / LOG_NAME).exists() and str(new) != settings.get("moving_to"):
        if ask(f"There is already a Wildlife Library there:\n{new}\n\nUse that one?",
               ["Cancel", "Use that one"], "Use that one", "Cancel") == "Use that one":
            _use_existing(old, new)
        return
    files = [Path(r) / f for r, _, fs in os.walk(old) for f in fs if f != ".DS_Store"]
    size = 0
    for f in files:
        try:
            size += f.stat().st_size
        except OSError:
            pass
    probe = dest
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    free = shutil.disk_usage(probe).free
    if free < size * 1.02 + 200e6:
        tell(f"There is not enough room there.\n\nYour sorted photos need {_gb(size)}, "
             f"but there is only {_gb(free)} free.")
        return
    nphotos = sum(1 for f in files if f.suffix.lower() in PHOTO_EXTS | RAW_EXTS)
    if ask(f"Copy your {nphotos:,} sorted photos ({_gb(size)}) to:\n{new}\n\n"
           "This can take a few hours. Keep both discs connected. You can carry on working - a window "
           "comes up when it is finished.\n\nAfterwards the old library is kept as a backup, renamed to\n"
           f"\"{OLD_COPY_NAME}\".\nYou can delete it yourself when you are happy.",
           ["Cancel", "Copy them"], "Copy them", "Cancel") != "Copy them":
        return
    move_library(old, new, files)


def move_library(old, new, files=None):
    import fcntl
    lock = open(MOVE_LOCK, "a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        tell("Your sorted photos are already being moved.")
        return
    old, new = Path(old), Path(new)
    _quit_viewer()
    settings = _load_settings()
    settings["moving_to"] = str(new)
    _save_settings(settings)
    if files is None:
        files = [Path(r) / f for r, _, fs in os.walk(old) for f in fs if f != ".DS_Store"]
    total = len(files)

    def status(**kw):
        try:
            MOVE_STATUS.write_text(json.dumps(dict(kw, total=total, to=str(new), frm=str(old))))
        except OSError:
            pass

    problems = []
    status(state="copying", done=0)
    _keep_awake()
    for k, f in enumerate(files, 1):
        d = new / f.relative_to(old)
        try:
            if not (d.exists() and d.stat().st_size == f.stat().st_size):   # carries on after a stop
                d.parent.mkdir(parents=True, exist_ok=True)
                tmp = d.with_name(d.name + ".copying")
                shutil.copy2(f, tmp)
                os.replace(tmp, d)
        except Exception as e:
            problems.append(f"{f.name}: {e}")
            if len(problems) > 20:
                break
        if k % 25 == 0 or k == total:
            status(state="copying", done=k)
    missing = [f for f in files
               if not (new / f.relative_to(old)).exists()
               or (new / f.relative_to(old)).stat().st_size != f.stat().st_size]
    if problems or missing:
        status(state="failed", done=total - len(missing))
        lock.close()
        tell(f"The copy did not finish ({len(missing):,} files are missing on the new disc - is it "
             "full, or was a disc disconnected?).\n\nNothing is lost: your sorted photos are still where "
             "they were, and Wildlife Sorter keeps using them.\n\nChoose My sorted photos > Move to another "
             "disc again and it carries on where it stopped.\n\n" + "\n".join(problems[:5]))
        return
    _fix_paths(new, old, new)
    try:
        _fix_paths(new, old.resolve(), new.resolve())
    except OSError:
        pass
    settings = _load_settings()
    settings["library"] = str(new.resolve())
    settings["library_chosen"] = True
    settings.pop("moving_to", None)
    _save_settings(settings)
    backup = old.with_name(OLD_COPY_NAME)
    n = 2
    while backup.exists():
        backup = old.with_name(f"{OLD_COPY_NAME} {n}")
        n += 1
    renamed = True
    try:
        os.rename(old, backup)
    except OSError:
        renamed = False
    status(state="done", done=total)
    lock.close()
    subprocess.Popen(["afplay", "/System/Library/Sounds/Glass.aiff"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    msg = (f"Finished! Your sorted photos are now kept here:\n{new}\n\n"
           "From now on, newly sorted photos go there too.\n\n")
    msg += (f"The old library is kept as a backup:\n{backup}\nYou can delete it in Finder when you are happy."
            if renamed else f"The old library is still here as a backup:\n{old}\n"
                            "You can delete it in Finder when you are happy.")
    if ask(msg, ["Close", "My sorted photos"], "My sorted photos") == "My sorted photos":
        start_viewer_in_background()


def _use_existing(old, chosen=None):
    if chosen is None:
        picked = _choose_folders("Choose your Wildlife Library on the other disc", multiple=False)
        if not picked:
            return
        chosen = Path(picked[0])
        if not (chosen / LOG_NAME).exists() and (chosen / "Wildlife Library" / LOG_NAME).exists():
            chosen = chosen / "Wildlife Library"
    if not (chosen / LOG_NAME).exists():
        tell("That folder is not a Wildlife Library (sorted photos).\n\nPlease choose the folder called "
             "\"Wildlife Library\".")
        return
    if old is not None:
        _fix_paths(chosen, old, chosen)
        try:
            _fix_paths(chosen, Path(old).resolve(), chosen.resolve())
        except OSError:
            pass
    settings = _load_settings()
    settings["library"] = str(chosen.resolve())
    settings["library_chosen"] = True
    _save_settings(settings)
    tell(f"Done. Your sorted photos are now taken from here:\n{chosen}\n\n"
         "Newly sorted photos go there too.")



# ----------------------------------------------------------------------------- copy to another disc
EXPORT_STATUS = HERE / "_export_status.json"
EXPORT_NAME = "Sorted Photos"


def _export_window():
    try:
        st = json.loads(EXPORT_STATUS.read_text())
    except Exception:
        st = {}
    msg = "Your sorted photos are being copied to another disc."
    if st.get("total"):
        msg += f"\n\n{st.get('done', 0):,} of {st['total']:,} files copied."
    if st.get("to"):
        msg += f"\n\nTo: {st['to']}"
    msg += "\n\nKeep both discs connected. A window comes up when it is finished."
    ask(msg, ["OK"], "OK", "OK")


def _export_plan(lib):
    """-> [(source folder in the library, folder in the copy)]: the animals under 'Wildlife', and
    each of Willie's own categories (Grandchildren, Family...) as its own folder.
    Check me, the AI's 'no animal' folders and the program's files are left out."""
    lib = Path(lib)
    plan = []
    for g in sorted(lib.iterdir()):
        if g.is_dir() and not g.name.startswith((".", "_")):
            plan.append((g, Path("Wildlife") / g.name))
    cats = list(DEFAULT_CATEGORIES)
    try:
        cats += [ln.strip() for ln in (lib / CATEGORIES_FILE).read_text(encoding="utf-8").splitlines()
                 if ln.strip()]
    except OSError:
        pass
    for c in dict.fromkeys(cats):
        d = lib / "_No animal" / safe_name(c)
        if d.is_dir():
            head, _, name = safe_name(c).partition(" - ")
            # 'Grandchildren - Anna' -> Grandchildren/Anna (the general Grandchildren photos sit beside them)
            plan.append((d, Path(head) / name if name and head in cats else Path(safe_name(c))))
    return plan


def export_flow():
    """Copy to another disc: a neat copy of the finished folders. The library stays as it is."""
    settings = _load_settings()
    lib = settings.get("library")
    if not lib or not Path(lib).is_dir():
        tell(_place_text(lib))
        return
    plan = _export_plan(lib)
    if not plan:
        tell("There are no sorted photos to copy yet.")
        return
    shown = "\n".join(f"-  {dst}" for _, dst in plan if dst.parts[0] != "Wildlife")
    if ask("Copy your sorted photos to another disc?\n\nYou get one folder \"" + EXPORT_NAME + "\" with:\n"
           "-  Wildlife (Birds, Mammals, Reptiles... one folder per animal)\n" + shown +
           "\n\nCheck me and the program's own files are left out. Your Wildlife Library stays as it is.",
           ["Cancel", "Choose disc"], "Choose disc", "Cancel") != "Choose disc":
        return
    picked = _choose_folders("Choose the disc (or a folder on it) for the copy", multiple=False)
    if not picked:
        return
    dest = Path(picked[0]) / EXPORT_NAME
    try:
        if Path(lib).resolve() in dest.resolve().parents or dest.resolve() == Path(lib).resolve():
            tell("Please choose a place outside your Wildlife Library.")
            return
    except OSError:
        pass
    jobs = []
    for src, rel in plan:
        for root, _, files in os.walk(src):
            for f in files:
                if f == ".DS_Store" or f.startswith("._"):
                    continue
                a = Path(root) / f
                jobs.append((a, dest / rel / a.relative_to(src)))
    size = 0
    for a, _ in jobs:
        try:
            size += a.stat().st_size
        except OSError:
            pass
    already = 0
    for a, b in jobs:
        try:
            if b.exists() and b.stat().st_size == a.stat().st_size:
                already += a.stat().st_size
        except OSError:
            pass
    free = shutil.disk_usage(Path(picked[0])).free
    if free < (size - already) * 1.02 + 200e6:
        tell(f"There is not enough room there.\n\nThe copy needs {_gb(size - already)}, "
             f"but there is only {_gb(free)} free.")
        return
    nphotos = sum(1 for a, _ in jobs if a.suffix.lower() in PHOTO_EXTS | RAW_EXTS)
    # what is in an earlier copy but no longer in the library (moved, deleted, renamed)
    extra = _export_extras(dest, jobs)
    ours = (dest / EXPORT_MARK).exists() or (dest / "Wildlife").is_dir()   # also a copy made before the mark
    n_extra = sum(1 for f in extra if f.suffix.lower() in PHOTO_EXTS | RAW_EXTS)
    text = f"Copy {nphotos:,} photos ({_gb(size)}) to:\n{dest}\n\n"
    if already:
        text += "A copy made earlier is there: only new and changed photos are copied.\n\n"
    if extra and ours:
        text += (f"{n_extra:,} photos in that copy are no longer in your library (you moved, renamed or "
                 "deleted them). They go to the Trash of that disc, so the copy matches your library. "
                 "You can still take them out of the Trash.\n\n")
    elif extra:
        text += (f"That folder has {len(extra):,} files that are not from your library. They are left "
                 "alone.\n\n")
    text += ("This can take a while. Keep both discs connected. You can carry on working - a window "
             "comes up when it is finished.")
    if ask(text, ["Cancel", "Copy"], "Copy", "Cancel") != "Copy":
        return
    export_copy(jobs, dest, extra if ours or not dest.exists() else [])


EXPORT_MARK = ".wildlife-sorter-copy"      # marks a folder made by Copy to another disc


def _export_extras(dest, jobs):
    """Files in an earlier copy that the library does not have any more."""
    if not dest.is_dir():
        return []
    want = {str(b) for _, b in jobs}
    out = []
    for root, _, files in os.walk(dest):
        for f in files:
            if f in (".DS_Store", EXPORT_MARK, BEST_MARK) or f.startswith("._") or f.endswith(".copying"):
                continue
            p = Path(root) / f
            if str(p) not in want:
                out.append(p)
    return out


def best_flow():
    """Save the best photos of every animal (Focus tab): copies into a folder Willie chooses."""
    try:
        job = json.loads((HERE / BEST_JOB).read_text())
    except Exception:
        return
    settings = _load_settings()
    lib = settings.get("library") or ""
    n = job["n"]
    name = f"Best {n} photos"
    text = (f"Save the best photos of every animal?\n\n{job['photos']:,} photos of {job['animals']:,} "
            f"animals (at most {n} of each, the sharpest first - never a blurry one).\n\n"
            f"You get one folder \"{name}\" with a folder for every animal. "
            "Your Wildlife Library stays as it is.")
    if job.get("missing"):
        text += (f"\n\nNote: {job['missing']:,} photos are not measured yet, so they are left out. "
                 "To include them: Focus tab - All animals - Measure the focus, then save again.")
    if ask(text, ["Cancel", "Choose folder"], "Choose folder", "Cancel") != "Choose folder":
        return
    picked = _choose_folders("Choose where to put the folder \"" + name + "\"", multiple=False)
    if not picked:
        return
    dest = Path(picked[0]) / name
    try:
        if lib and (Path(lib).resolve() in dest.resolve().parents or dest.resolve() == Path(lib).resolve()):
            tell("Please choose a place outside your Wildlife Library.")
            return
    except OSError:
        pass
    jobs = [(Path(a), dest / b) for a, b in job["jobs"]]
    size = sum(a.stat().st_size for a, _ in jobs if a.exists())
    free = shutil.disk_usage(Path(picked[0])).free
    if free < size * 1.02 + 200e6:
        tell(f"There is not enough room there.\n\nThe photos need {_gb(size)}, but there is only {_gb(free)} free.")
        return
    # saved before? then photos that are no longer among the best go to the Trash, so it stays up to date
    extra = _export_extras(dest, jobs) if (dest / BEST_MARK).exists() else []
    if extra:
        if ask(f"This folder was made before. {len(extra):,} files in it are no longer among the best "
               "(or were deleted). They go to the Trash, so the folder has only the best.",
               ["Cancel", "OK"], "OK", "Cancel") != "OK":
            return
    export_copy(jobs, dest, extra, mark=BEST_MARK, what="best photos")


def export_copy(jobs, dest, extra=(), mark=None, what=None):
    import fcntl
    lock = open(HERE / "_exporting.lock", "a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        tell("A copy is already being made.")
        return
    total = len(jobs)

    def status(**kw):
        try:
            EXPORT_STATUS.write_text(json.dumps(dict(kw, total=total, to=str(dest))))
        except OSError:
            pass

    _keep_awake()
    problems, copied = [], 0
    status(state="copying", done=0)
    for k, (a, b) in enumerate(jobs, 1):
        try:
            if not (b.exists() and b.stat().st_size == a.stat().st_size):
                b.parent.mkdir(parents=True, exist_ok=True)
                tmp = b.with_name(b.name + ".copying")
                shutil.copy2(a, tmp)
                os.replace(tmp, b)
                copied += 1
        except Exception as e:
            problems.append(f"{a.name}: {e}")
            if len(problems) > 20:
                break
        if k % 25 == 0 or k == total:
            status(state="copying", done=k)
    try:
        dest.mkdir(parents=True, exist_ok=True)
        (dest / (mark or EXPORT_MARK)).write_text("Made by Wildlife Sorter\n")
    except OSError:
        pass
    trashed = 0
    if extra and not problems:              # make the copy match the library: the rest to the Trash
        for i in range(0, len(extra), 100):
            ok, err = _to_trash(extra[i:i + 100])
            if not ok:
                problems.append("Trash: " + err)
                break
            trashed += len(extra[i:i + 100])
        for root, dirs, files in os.walk(dest, topdown=False):   # folders left empty
            if Path(root) != dest:
                left = [f for f in os.listdir(root) if f not in (".DS_Store",)]
                if not left:
                    try:
                        dsf = Path(root) / ".DS_Store"
                        if dsf.exists():
                            dsf.unlink()
                        os.rmdir(root)
                    except OSError:
                        pass
    status(state="done", done=total)
    lock.close()
    subprocess.Popen(["afplay", "/System/Library/Sounds/Glass.aiff"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if problems:
        msg = (f"The copy did not finish ({len(problems)} problems - is the disc full, or was it "
               "disconnected?).\n\n" + ("Save the best photos again" if what else "Choose Copy to another disc again")
               + " and it carries on where it stopped.\n\n" + "\n".join(problems[:5]))
    else:
        msg = (f"Finished! Your {what or 'sorted photos'} are copied to:\n{dest}\n\n"
               f"{copied:,} files copied" + (" (the others were there already)." if copied < total else ".")
               + (f"\n{trashed:,} files that are no longer in your library went to the Trash of that disc."
                  if trashed else ""))
    if ask(msg, ["Close", "Show in Finder"], "Show in Finder") == "Show in Finder":
        subprocess.run(["open", str(dest)])

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--viewer":
        viewer_main()
    elif len(sys.argv) > 1 and sys.argv[1] == "--home":
        home_main(sys.argv[2] if len(sys.argv) > 2 else "home")
    elif len(sys.argv) > 1 and sys.argv[1] == "--recheck":
        import fcntl
        _rc_lock = open(HERE / "_recheck.lock", "a")
        try:
            fcntl.flock(_rc_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            sys.exit("The AI is already looking again.")
        _share_the_mac()
        try:
            recheck_check_me()
        except Exception as ex:
            traceback.print_exc()
            (HERE / RECHECK_STATUS).write_text(json.dumps({"state": "done", "summary":
                f"Something went wrong: {type(ex).__name__}: {ex}"}))
    elif len(sys.argv) > 1 and sys.argv[1] == "--focus":
        import fcntl
        _fc_lock = open(HERE / FOCUS_LOCK, "a")
        try:
            fcntl.flock(_fc_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            sys.exit("The focus is already being measured.")
        _share_the_mac()
        try:
            focus_job()
        except Exception as ex:
            traceback.print_exc()
            (HERE / FOCUS_STATUS).write_text(json.dumps({"state": "done", "error":
                f"Something went wrong: {type(ex).__name__}: {ex}"}))
    elif len(sys.argv) > 1 and sys.argv[1] == "--add-keywords":
        import fcntl
        _kw_lock = open(HERE / "_keywords.lock", "a")
        try:
            fcntl.flock(_kw_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            sys.exit("Keywords are already being added.")
        add_missing_keywords(sys.argv[2] if len(sys.argv) > 2 else None)
    elif len(sys.argv) > 1 and sys.argv[1] == "--app2":
        # Wildlife Sorter app v3: --app2 STATUS_FILE folder [folder ...]
        app2_entry(sys.argv[2], sys.argv[3:])
    elif len(sys.argv) > 1 and sys.argv[1] == "--app":
        # Wildlife Sorter app: --app STATUS_FILE folder [folder ...]
        try:
            app_main(sys.argv[3:], sys.argv[2])
        except Exception as e:
            _set_status(sys.argv[2], f"FINISHED\nSomething went wrong: {type(e).__name__}: {e}")
            raise
    else:
        main()
