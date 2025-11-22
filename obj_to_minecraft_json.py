"""
OBJ to Minecraft JSON Converter
Converts OBJ models to Minecraft JSON format compatible with Blockbench
Preserves full mesh geometry detail and generates combined texture atlas
"""

import json
from pathlib import Path
from collections import defaultdict
try:
    from PIL import Image
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False
    print("⚠ PIL/Pillow not available. Install with: pip install Pillow")


class OBJToMinecraftJSON:
    def __init__(self, obj_file: str, mtl_file: str = None):
        self.obj_file = obj_file
        self.mtl_file = mtl_file
        self.vertices = []
        self.texture_coords = []
        self.normals = []
        self.objects = {}
        self.current_object = None
        self.materials = {}
        self.current_material = None
        
    def parse_mtl(self):
        """Parse MTL file to extract texture information"""
        if not self.mtl_file or not Path(self.mtl_file).exists():
            return
        
        current_mat = None
        with open(self.mtl_file, 'r') as f:
            for line in f:
                line = line.strip()
                if line.startswith('newmtl '):
                    current_mat = line.split()[1]
                    self.materials[current_mat] = {}
                elif line.startswith('map_Kd ') and current_mat:
                    texture = line.split()[1]
                    self.materials[current_mat]['texture'] = texture
    
    def parse_obj(self):
        """Parse OBJ file"""
        with open(self.obj_file, 'r') as f:
            for line in f:
                line = line.strip()
                
                if line.startswith('o '):
                    self.current_object = line.split()[1]
                    self.objects[self.current_object] = {
                        'faces': [],
                        'material': None
                    }
                    
                elif line.startswith('v '):
                    parts = line.split()
                    vertex = [float(parts[1]), float(parts[2]), float(parts[3])]
                    self.vertices.append(vertex)
                    
                elif line.startswith('vt '):
                    parts = line.split()
                    uv = [float(parts[1]), float(parts[2]) if len(parts) > 2 else 0.0]
                    self.texture_coords.append(uv)
                
                elif line.startswith('vn '):
                    parts = line.split()
                    normal = [float(parts[1]), float(parts[2]), float(parts[3])]
                    self.normals.append(normal)
                    
                elif line.startswith('f '):
                    parts = line.split()[1:]
                    face_data = []
                    for part in parts:
                        indices = part.split('/')
                        v_idx = int(indices[0]) - 1
                        vt_idx = int(indices[1]) - 1 if len(indices) > 1 and indices[1] else None
                        vn_idx = int(indices[2]) - 1 if len(indices) > 2 and indices[2] else None
                        face_data.append({'v': v_idx, 'vt': vt_idx, 'vn': vn_idx})
                    
                    if self.current_object:
                        self.objects[self.current_object]['faces'].append({
                            'data': face_data,
                            'material': self.current_material
                        })
                    
                elif line.startswith('usemtl '):
                    self.current_material = line.split()[1]
                    if self.current_object:
                        self.objects[self.current_object]['material'] = self.current_material
    
    def get_bounding_box(self, vertices):
        """Calculate bounding box for a set of vertices"""
        if not vertices:
            return [0, 0, 0], [0, 0, 0]
        
        min_x = min(v[0] for v in vertices)
        max_x = max(v[0] for v in vertices)
        min_y = min(v[1] for v in vertices)
        max_y = max(v[1] for v in vertices)
        min_z = min(v[2] for v in vertices)
        max_z = max(v[2] for v in vertices)
        
        return [min_x, min_y, min_z], [max_x, max_y, max_z]
    
    def calculate_face_uv(self, face_data):
        """Calculate UV coordinates for a face"""
        uvs = []
        for fv in face_data:
            if fv['vt'] is not None and fv['vt'] < len(self.texture_coords):
                uv = self.texture_coords[fv['vt']]
                uvs.append([uv[0] * 16, (1 - uv[1]) * 16])
            else:
                uvs.append([0, 0])
        return uvs
    
    def create_element_from_face(self, face_idx, face_info, obj_name, scale, center_offset, uv_mapping=None):
        """Create a Minecraft element (cube) from a face"""
        face_data = face_info['data']
        face_vertices = [self.vertices[fv['v']] for fv in face_data]
        
        min_pos, max_pos = self.get_bounding_box(face_vertices)
        
        from_pos = [
            (min_pos[0] - center_offset[0]) * scale + 8,
            (min_pos[1] - center_offset[1]) * scale + 8,
            (min_pos[2] - center_offset[2]) * scale + 8
        ]
        
        to_pos = [
            (max_pos[0] - center_offset[0]) * scale + 8,
            (max_pos[1] - center_offset[1]) * scale + 8,
            (max_pos[2] - center_offset[2]) * scale + 8
        ]
        
        min_thickness = 0.01
        for i in range(3):
            if abs(to_pos[i] - from_pos[i]) < min_thickness:
                mid = (from_pos[i] + to_pos[i]) / 2
                from_pos[i] = mid - min_thickness / 2
                to_pos[i] = mid + min_thickness / 2

        from_pos = [max(0, min(16, x)) for x in from_pos]
        to_pos = [max(0, min(16, x)) for x in to_pos]
        
        material = face_info['material']

        texture = "#0"
        if not uv_mapping:
            if material and material in self.materials and 'texture' in self.materials[material]:
                texture_name = self.materials[material]['texture'].replace('.png', '')
                texture = f"#{texture_name}"

        uvs = self.calculate_face_uv(face_data)
 
        if len(uvs) >= 3:
            u_coords = [uv[0] for uv in uvs]
            v_coords = [uv[1] for uv in uvs]
            uv_bounds = [
                min(u_coords),
                min(v_coords),
                max(u_coords),
                max(v_coords)
            ]
        else:
            uv_bounds = [0, 0, 16, 16]
 
        if uv_mapping and material:
            uv_bounds = self.adjust_uv_for_atlas(uv_bounds, material, uv_mapping)
  
        element = {
            "name": f"{obj_name}_f{face_idx}",
            "from": from_pos,
            "to": to_pos,
            "faces": {
                "north": {"uv": uv_bounds, "texture": texture},
                "east": {"uv": uv_bounds, "texture": texture},
                "south": {"uv": uv_bounds, "texture": texture},
                "west": {"uv": uv_bounds, "texture": texture},
                "up": {"uv": uv_bounds, "texture": texture},
                "down": {"uv": uv_bounds, "texture": texture}
            }
        }
        
        return element
    
    def create_texture_atlas(self, output_dir: Path):
        """Combine all textures into a single atlas for Minecraft"""
        if not PIL_AVAILABLE:
            print("⚠ Skipping texture atlas creation (PIL not available)")
            return None

        texture_files = []
        for mat_name, mat_data in self.materials.items():
            if 'texture' in mat_data:
                tex_path = output_dir / mat_data['texture']
                if tex_path.exists():
                    texture_files.append((mat_name, tex_path))
        
        if not texture_files:
            print("⚠ No texture files found")
            return None
        
        print(f"\nCreating texture atlas from {len(texture_files)} textures...")
    
        images = []
        max_width = 0
        total_height = 0
        
        for mat_name, tex_path in texture_files:
            img = Image.open(tex_path)
            images.append((mat_name, img))
            max_width = max(max_width, img.width)
            total_height += img.height
            print(f"  Loaded: {tex_path.name} ({img.width}x{img.height})")
  
        atlas = Image.new('RGBA', (max_width, total_height))
  
        y_offset = 0
        uv_mapping = {}
        
        for mat_name, img in images:
            atlas.paste(img, (0, y_offset))
            uv_mapping[mat_name] = {
                'y_offset': y_offset,
                'height': img.height,
                'total_height': total_height
            }
            y_offset += img.height
        
        atlas_path = output_dir / "texture_atlas.png"
        atlas.save(atlas_path)
        print(f"✓ Texture atlas created: {atlas_path.name} ({atlas.width}x{atlas.height})")
        
        return uv_mapping
    
    def adjust_uv_for_atlas(self, uv_bounds, material, uv_mapping):
        """Adjust UV coordinates for texture atlas"""
        if not uv_mapping or material not in uv_mapping:
            return uv_bounds
        
        mapping = uv_mapping[material]
        height_ratio = mapping['height'] / mapping['total_height']
        y_start = mapping['y_offset'] / mapping['total_height']
        
        u_min, v_min, u_max, v_max = uv_bounds
        
        v_min_atlas = y_start * 16 + (v_min / 16) * height_ratio * 16
        v_max_atlas = y_start * 16 + (v_max / 16) * height_ratio * 16
        
        return [u_min, v_min_atlas, u_max, v_max_atlas]
    
    def normalize_vertices_to_minecraft_bounds(self):
        """Normalize all vertices to fit within Minecraft's 0-16 coordinate space"""
        if not self.vertices:
            return 1.0, [0, 0, 0]
        
        min_pos, max_pos = self.get_bounding_box(self.vertices)
        
        dimensions = [
            max_pos[0] - min_pos[0],
            max_pos[1] - min_pos[1],
            max_pos[2] - min_pos[2]
        ]
        
        max_dimension = max(dimensions)
        
        scale = 15.9 / max_dimension if max_dimension > 0 else 1.0
        
        center = [
            (min_pos[0] + max_pos[0]) / 2,
            (min_pos[1] + max_pos[1]) / 2,
            (min_pos[2] + max_pos[2]) / 2
        ]
        
        print(f"Model bounds: {min_pos} to {max_pos}")
        print(f"Dimensions: {dimensions}")
        print(f"Scale factor: {scale}")
        print(f"Center offset: {center}")
        
        return scale, center
    
    def convert_to_minecraft_json(self, output_file: str, texture_size=None, create_atlas=True):
        """Convert OBJ to Minecraft JSON format with full detail preservation"""
        print("Parsing files...")
        self.parse_mtl()
        self.parse_obj()
        
        print(f"Found {len(self.vertices)} vertices")
        print(f"Found {len(self.objects)} objects")
        
        scale, center = self.normalize_vertices_to_minecraft_bounds()
        
        output_dir = Path(output_file).parent
        
        uv_mapping = None
        if create_atlas and PIL_AVAILABLE:
            uv_mapping = self.create_texture_atlas(output_dir)
        
        textures = {}
        if uv_mapping:
            textures["0"] = "texture_atlas"
            atlas_path = output_dir / "texture_atlas.png"
            if atlas_path.exists():
                img = Image.open(atlas_path)
                if texture_size is None:
                    texture_size = [img.width, img.height]
        else:
            for mat_name, mat_data in self.materials.items():
                if 'texture' in mat_data:
                    texture_name = mat_data['texture'].replace('.png', '')
                    textures[texture_name] = mat_data['texture']
            
            if not textures:
                textures["0"] = "texture"
            
            if texture_size is None:
                texture_size = [64, 64]
        
        print("\nConverting faces to elements...")
        elements = []
        total_faces = sum(len(obj_data['faces']) for obj_data in self.objects.values())
        face_count = 0
        
        for obj_name, obj_data in self.objects.items():
            print(f"  Processing {obj_name}: {len(obj_data['faces'])} faces")
            
            for face_idx, face_info in enumerate(obj_data['faces']):
                element = self.create_element_from_face(face_idx, face_info, obj_name, scale, center, uv_mapping)
                elements.append(element)
                
                face_count += 1
                if face_count % 100 == 0:
                    print(f"    Progress: {face_count}/{total_faces} faces")
        
        print(f"\nCreated {len(elements)} elements")
  
        minecraft_json = {
            "credit": "Converted from OBJ - FIM-92 Stinger",
            "texture_size": texture_size,
            "textures": textures,
            "elements": elements
        }
        
        print(f"\nWriting to {output_file}...")
        with open(output_file, 'w') as f:
            json.dump(minecraft_json, f, indent=2)
        
        print(f"\n✓ Conversion complete!")
        print(f"  - Total vertices: {len(self.vertices)}")
        print(f"  - Total objects: {len(self.objects)}")
        print(f"  - Total elements: {len(elements)}")
        print(f"  - Textures: {len(textures)}")
        
        return minecraft_json


def main():
    """Main conversion function"""
    import sys

    script_dir = Path(__file__).parent

    obj_files = list(script_dir.glob("*.obj"))
    
    if not obj_files:
        print("❌ No OBJ files found in the current directory!")
        return
 
    if len(obj_files) > 1:
        print(f"\n📁 Found {len(obj_files)} OBJ files:")
        for i, obj_file in enumerate(obj_files, 1):
            print(f"  {i}. {obj_file.name}")
        
        choice = input("\nConvert which file? (number, 'all', or press Enter for all): ").strip()
        
        if choice.lower() == 'all' or choice == '':
            files_to_convert = obj_files
        else:
            try:
                idx = int(choice) - 1
                if 0 <= idx < len(obj_files):
                    files_to_convert = [obj_files[idx]]
                else:
                    print("❌ Invalid choice!")
                    return
            except ValueError:
                print("❌ Invalid input!")
                return
    else:
        files_to_convert = obj_files

    for obj_file in files_to_convert:
        obj_file = str(obj_file)
        mtl_file = obj_file.replace('.obj', '.mtl')
        
        if not Path(mtl_file).exists():
            mtl_file = None
            print("⚠ No MTL file found")
        
        print(f"\n{'='*60}")
        print(f"Converting: {Path(obj_file).name}")
        if mtl_file:
            print(f"Materials: {Path(mtl_file).name}")
        
        output_file = obj_file.replace('.obj', '_minecraft.json')
   
        converter = OBJToMinecraftJSON(obj_file, mtl_file)
        converter.convert_to_minecraft_json(output_file, create_atlas=True)
        
        print(f"\n📁 Output Files:")
        print(f"   - {Path(output_file).name}")
        atlas_path = script_dir / "texture_atlas.png"
        if atlas_path.exists():
            print(f"   - texture_atlas.png (combined textures)")
    
    if not PIL_AVAILABLE:
        print(f"\n⚠ To enable texture atlas generation, install Pillow:")
        print(f"   pip install Pillow")


if __name__ == "__main__":
    main()
