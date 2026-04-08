import os
import json
import textwrap
import argparse
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.patches as patches

def load_transcript_vizualize(file_path):
    """Loads transcript data from a JSON file."""
    with open(file_path, 'r') as f:
        return json.load(f)

def extract_records(data):
    """Extracts valid records into a Pandas DataFrame."""
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except json.JSONDecodeError:
            print("Error: The provided string is not valid JSON.")
            return pd.DataFrame()

    records = []
    for item in data:
        if item.get('start') is not None and item.get('end') is not None and item.get('speaker') is not None:
            records.append({
                'start': item['start'], 
                'end': item['end'], 
                'speaker': item['speaker'], 
                'text': item.get('text', '')
            })
    return pd.DataFrame(records)

def generate_timeline(df, output_path, speaker_names=None):
    """Generates and saves the timeline plot from the DataFrame."""
    if df.empty:
        print("No valid transcript data found.")
        return

    # Default speaker names if none are provided
    if speaker_names is None:
        speaker_names = ["Pearson 1", "Pearson 2", "Both"]

    max_time = df['end'].max()
    speakers = sorted(df['speaker'].unique())
    num_speakers = len(speakers)

    # 1. Flip figure dimensions: Stretch X for time, Y is based on number of speakers
    fig, ax = plt.subplots(figsize=(max(15, max_time * 0.8), max(5, num_speakers * 2.0)))

    colors = {0: '#e6f2ff', 1: '#fff0e6', 2: '#e6ffe6'}
    edge_colors = {0: '#1f77b4', 1: '#ff7f0e', 2: '#2ca02c'}

    # Draw a top horizontal time line
    ax.hlines(y=-0.8, xmin=0, xmax=max_time, color='black', linewidth=2, zorder=1)

    # Plot each transcript segment as a box aligned to its exact time
    for _, row in df.iterrows():
        speaker = row['speaker']
        start = row['start']
        end = row['end']
        text = row['text']
        
        # Calculate box position (X is time, Y is speaker lane)
        x_pos = start
        y_pos = speaker
        height = 0.7  # Fixed lane height so boxes don't overlap into other lanes
        
        # 2. Text Wrapping Logic for Horizontal Layout
        # We calculate wrap width based on text length to force text into max ~3 lines
        ideal_wrap_width = max(15, len(text) // 3 + 1)
        wrapped_lines = textwrap.wrap(text, width=ideal_wrap_width)
        wrapped_text = "\n".join(wrapped_lines)
        
        # Estimate width needed for the text (0.15 acts as a data coordinate multiplier)
        longest_line_len = max([len(line) for line in wrapped_lines]) if wrapped_lines else 0
        estimated_text_width = longest_line_len * 0.15
        
        # Use the maximum of: actual duration, required text width, or a hard minimum
        width = max(end - start, estimated_text_width, 1.5)
        
        # Draw the rectangle
        rect = patches.Rectangle(
            (x_pos, y_pos - height/2), width, height,
            linewidth=1.5, edgecolor=edge_colors.get(speaker, 'gray'),
            facecolor=colors.get(speaker, 'lightgray'), zorder=2
        )
        ax.add_patch(rect)
        
        # Add text centered in the newly sized box
        ax.text(
            x_pos + width/2, y_pos, wrapped_text,
            ha='center', va='center', fontsize=9, zorder=3,
            color='black'
        )
        
        # Add time ticks on the top horizontal line
        ax.vlines(x=start, ymin=-0.85, ymax=-0.75, color='black', zorder=2)
        ax.text(start, -0.9, f'{start:.1f}s', ha='center', va='bottom', fontsize=8)

    # Formatting the plot
    ax.set_xlim(-1, max_time + 2)
    # Invert Y axis so Speaker 0 is at the top
    ax.set_ylim(num_speakers - 0.5, -1.5) 

    # Set Y ticks to be speaker rows
    ax.set_yticks(speakers)
    yticklabels = [f'Speaker {speaker_names[s]}' if s < len(speaker_names) else f'Speaker {s}' for s in speakers]
    ax.set_yticklabels(yticklabels, fontsize=12, fontweight='bold')

    ax.set_xlabel('Time (seconds)', fontsize=12)
    ax.set_title('Horizontal Transcript Timeline', fontsize=16, pad=30)

    # Remove some spines for a cleaner look
    ax.spines['right'].set_visible(False)
    ax.spines['bottom'].set_visible(False)
    ax.spines['top'].set_visible(False)
    
    # Change grid to X-axis to show vertical time guide lines
    ax.grid(axis='x', linestyle='--', alpha=0.3) 

    plt.tight_layout()
    
    # Ensure the output directory exists before saving
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    
    plt.savefig(output_path, dpi=150)
    print(f"Horizontal timeline successfully saved to: {output_path}")


def main():
    # Set up argument parsing for command-line execution
    parser = argparse.ArgumentParser(description="Generate a transcript timeline chart.")
    parser.add_argument('-i', '--input', type=str, default='output/tester.json', help='Path to input JSON file.')
    parser.add_argument('-o', '--output', type=str, default='output/transcript_timeline-tester.png', help='Path to save output PNG.')
    
    args = parser.parse_args()

    # 1. Load Data
    try:
        data = load_transcript_vizualize(args.input)
    except FileNotFoundError:
        print(f"Error: The input file '{args.input}' was not found.")
        return
    except json.JSONDecodeError:
        print(f"Error: The input file '{args.input}' contains invalid JSON.")
        return

    # 2. Process Data
    df = extract_records(data)

    # 3. Generate Timeline
    generate_timeline(df, args.output)

if __name__ == "__main__":
    main()