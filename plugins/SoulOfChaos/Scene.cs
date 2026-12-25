using Last.Management;
using Last.Map;
using Object = UnityEngine.Object;

namespace SoulOfChaos;

/// <summary>
/// The game's two controllers, for what runs on every frame or every step. Object.FindObjectOfType goes through the
/// whole scene, 16 to 20 ms on FF1 PR 1.2.1.0: more than a frame at 60 a second. So each is searched for once
/// and kept until the game destroys it, which Unity's == null tells.
/// </summary>
internal static class Scene
{
    private static MainGame? game;
    private static FieldMap? field;

    internal static MainGame? Game
    {
        get
        {
            if (game == null)
            {
                game = Object.FindObjectOfType<MainGame>();
            }
            return game;
        }
    }

    internal static FieldMap? Field
    {
        get
        {
            if (field == null)
            {
                field = Object.FindObjectOfType<FieldMap>();
            }
            return field;
        }
    }
}
